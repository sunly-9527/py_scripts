import asyncio
import aiohttp
import aiofiles
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
from pathlib import Path
import json
import time
from datetime import datetime
import schedule
from tqdm.asyncio import tqdm
import logging
from typing import List, Dict, Optional
import re

class ImageDownloader:
    def __init__(self, config_file: str = "config.json"):
        """初始化图片下载器"""
        self.config = self.load_config(config_file)
        self.setup_logging()
        self.session = None
        
    def load_config(self, config_file: str) -> dict:
        """加载配置文件"""
        default_config = {
            "apis": {
                "loliapi": "https://www.loliapi.com/acg/pc/",
                "custom_apis": []  # 用户可添加自定义API
            },
            "websites": [],  # 自定义网站列表
            "download": {
                "max_concurrent": 10,
                "batch_size": 10,
                "timeout": 30,
                "retry_times": 3,
                "base_save_path": "./download-images"
            },
            "filters": {
                "min_width": 800,
                "min_height": 600,
                "max_size_mb": 20,
                "allowed_formats": ["jpg", "jpeg", "png", "webp", "gif"]
            },
            "scheduler": {
                "enabled": False,
                "interval_hours": 24,
                "auto_download_count": 10
            }
        }
        
        try:
            with open(config_file, 'r', encoding='utf-8') as f:
                user_config = json.load(f)
                # 合并配置
                default_config.update(user_config)
                return default_config
        except FileNotFoundError:
            # 创建默认配置文件
            with open(config_file, 'w', encoding='utf-8') as f:
                json.dump(default_config, f, indent=2, ensure_ascii=False)
            print(f"已创建默认配置文件: {config_file}")
            return default_config
    
    def setup_logging(self):
        """设置日志"""
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler('image_downloader.log', encoding='utf-8'),
                logging.StreamHandler()
            ]
        )
        self.logger = logging.getLogger(__name__)
    
    def create_session_folder(self) -> str:
        """创建基于时间的会话文件夹"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        folder_path = Path(self.config["download"]["base_save_path"]) / f"session_{timestamp}"
        folder_path.mkdir(parents=True, exist_ok=True)
        return str(folder_path)
    
    async def get_session(self):
        """获取异步HTTP会话"""
        if self.session is None:
            timeout = aiohttp.ClientTimeout(total=self.config["download"]["timeout"])
            self.session = aiohttp.ClientSession(timeout=timeout)
        return self.session
    
    async def close_session(self):
        """关闭HTTP会话"""
        if self.session:
            await self.session.close()
            self.session = None
    
    async def fetch_from_api(self, api_url: str, count: int = 10) -> List[str]:
        """从API获取图片URL列表"""
        image_urls = []
        session = await self.get_session()
        
        try:
            # 对于LoliAPI，每次请求返回一张图片，需要多次请求
            if "loliapi.com" in api_url:
                self.logger.info(f"从LoliAPI获取 {count} 张图片...")
                for i in range(count):
                    async with session.get(api_url) as response:
                        if response.status == 200:
                            # LoliAPI返回重定向到实际图片URL
                            image_urls.append(str(response.url))
                        await asyncio.sleep(0.1)  # 避免请求过快
            else:
                # 自定义API处理
                self.logger.info(f"从自定义API获取图片: {api_url}")
                async with session.get(api_url) as response:
                    if response.status == 200:
                        data = await response.json()
                        # 这里需要根据具体API格式来解析，提供通用处理
                        if isinstance(data, list):
                            image_urls.extend([item.get('url', item) for item in data[:count]])
                        elif isinstance(data, dict):
                            if 'data' in data:
                                image_urls.extend([item.get('url') for item in data['data'][:count]])
                            elif 'url' in data:
                                image_urls.append(data['url'])
        except Exception as e:
            self.logger.error(f"API请求失败: {e}")
        
        return image_urls
    
    def crawl_website_images(self, website_url: str, max_images: int = 10) -> List[str]:
        """爬取网站图片"""
        image_urls = []
        
        try:
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
            }
            
            response = requests.get(website_url, headers=headers, timeout=30)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.content, 'html.parser')
            
            # 查找所有图片标签
            img_tags = soup.find_all('img')
            
            for img in img_tags[:max_images]:
                src = img.get('src') or img.get('data-src') or img.get('data-original')
                if src:
                    # 转换为绝对URL
                    full_url = urljoin(website_url, src)
                    if self.is_valid_image_url(full_url):
                        image_urls.append(full_url)
                        
            self.logger.info(f"从 {website_url} 爬取到 {len(image_urls)} 张图片")
            
        except Exception as e:
            self.logger.error(f"网站爬取失败 {website_url}: {e}")
        
        return image_urls
    
    def is_valid_image_url(self, url: str) -> bool:
        """验证是否为有效的图片URL"""
        allowed_formats = self.config["filters"]["allowed_formats"]
        url_lower = url.lower()
        
        # 检查文件扩展名
        for fmt in allowed_formats:
            if f'.{fmt}' in url_lower:
                return True
        
        # 检查是否包含图片相关关键词
        image_indicators = ['image', 'img', 'photo', 'pic', 'jpg', 'png', 'jpeg', 'gif', 'webp']
        return any(indicator in url_lower for indicator in image_indicators)
    
    async def download_image(self, session, url: str, save_path: str, semaphore) -> bool:
        """下载单张图片"""
        async with semaphore:
            try:
                async with session.get(url) as response:
                    if response.status == 200:
                        content = await response.read()
                        
                        # 检查文件大小
                        size_mb = len(content) / (1024 * 1024)
                        if size_mb > self.config["filters"]["max_size_mb"]:
                            self.logger.warning(f"图片过大跳过: {url} ({size_mb:.2f}MB)")
                            return False
                        
                        # 保存文件
                        async with aiofiles.open(save_path, 'wb') as f:
                            await f.write(content)
                        
                        self.logger.info(f"下载成功: {save_path}")
                        return True
                        
            except Exception as e:
                self.logger.error(f"下载失败 {url}: {e}")
                return False
        
        return False
    
    async def batch_download(self, image_urls: List[str], save_folder: str) -> Dict[str, int]:
        """批量下载图片"""
        if not image_urls:
            self.logger.warning("没有图片URL可供下载")
            return {"success": 0, "failed": 0}
        
        session = await self.get_session()
        semaphore = asyncio.Semaphore(self.config["download"]["max_concurrent"])
        
        tasks = []
        success_count = 0
        failed_count = 0
        
        # 创建保存文件夹
        Path(save_folder).mkdir(parents=True, exist_ok=True)
        
        self.logger.info(f"开始批量下载 {len(image_urls)} 张图片到: {save_folder}")
        
        for i, url in enumerate(image_urls):
            # 生成文件名
            file_extension = self.get_file_extension(url)
            filename = f"image_{i+1:03d}{file_extension}"
            save_path = Path(save_folder) / filename
            
            task = self.download_image(session, url, str(save_path), semaphore)
            tasks.append(task)
        
        # 执行下载任务，显示进度条
        results = await tqdm.gather(*tasks, desc="下载进度")
        
        success_count = sum(results)
        failed_count = len(results) - success_count
        
        self.logger.info(f"下载完成: 成功 {success_count}, 失败 {failed_count}")
        
        return {"success": success_count, "failed": failed_count}
    
    def get_file_extension(self, url: str) -> str:
        """从URL获取文件扩展名"""
        parsed = urlparse(url)
        path = parsed.path.lower()
        
        for fmt in self.config["filters"]["allowed_formats"]:
            if f'.{fmt}' in path:
                return f'.{fmt}'
        
        return '.jpg'  # 默认扩展名
    
    async def run_download_session(self, source_type: str = "api", 
                                 source_url: str = None, count: int = 10) -> str:
        """运行一次下载会话"""
        session_folder = self.create_session_folder()
        image_urls = []
        
        try:
            if source_type == "api":
                if source_url:
                    # 自定义API
                    image_urls = await self.fetch_from_api(source_url, count)
                else:
                    # 默认使用LoliAPI
                    image_urls = await self.fetch_from_api(
                        self.config["apis"]["loliapi"], count
                    )
            
            elif source_type == "website":
                if not source_url:
                    raise ValueError("网站爬取需要提供URL")
                image_urls = self.crawl_website_images(source_url, count)
            
            elif source_type == "mixed":
                # 混合模式：同时从API和网站获取
                api_count = count // 2
                web_count = count - api_count
                
                # API图片
                api_urls = await self.fetch_from_api(
                    self.config["apis"]["loliapi"], api_count
                )
                
                # 网站图片
                if self.config["websites"]:
                    web_urls = self.crawl_website_images(
                        self.config["websites"][0], web_count
                    )
                    image_urls = api_urls + web_urls
                else:
                    image_urls = api_urls
            
            # 批量下载
            if image_urls:
                results = await self.batch_download(image_urls, session_folder)
                self.logger.info(f"会话完成: {session_folder}, 下载结果: {results}")
            else:
                self.logger.warning("未获取到任何图片URL")
                
        except Exception as e:
            self.logger.error(f"下载会话失败: {e}")
        
        finally:
            await self.close_session()
        
        return session_folder
    
    def setup_scheduler(self):
        """设置定时任务"""
        if not self.config["scheduler"]["enabled"]:
            return
        
        interval_hours = self.config["scheduler"]["interval_hours"]
        count = self.config["scheduler"]["auto_download_count"]
        
        def scheduled_job():
            """定时任务执行的函数"""
            self.logger.info("执行定时下载任务...")
            asyncio.run(self.run_download_session("api", count=count))
        
        # 设置定时任务
        schedule.every(interval_hours).hours.do(scheduled_job)
        self.logger.info(f"定时任务已设置: 每 {interval_hours} 小时下载 {count} 张图片")
    
    def start_scheduler(self):
        """启动定时任务"""
        self.setup_scheduler()
        
        if self.config["scheduler"]["enabled"]:
            self.logger.info("定时任务已启动，按 Ctrl+C 退出...")
            try:
                while True:
                    schedule.run_pending()
                    time.sleep(60)  # 每分钟检查一次
            except KeyboardInterrupt:
                self.logger.info("定时任务已停止")
        else:
            self.logger.info("定时任务未启用")

# 使用示例
async def main():
    """主函数示例"""
    downloader = ImageDownloader()
    
    print("=== 图片批量下载器 ===")
    print("1. API下载 (LoliAPI)")
    print("2. 自定义API下载")
    print("3. 网站爬取下载")
    print("4. 启动定时任务")
    print("5. 退出")
    
    while True:
        choice = input("\n请选择操作 (1-5): ").strip()
        
        if choice == "1":
            count = int(input("请输入下载数量 (默认10): ") or "10")
            folder = await downloader.run_download_session("api", count=count)
            print(f"下载完成，保存位置: {folder}")
        
        elif choice == "2":
            api_url = input("请输入自定义API URL: ").strip()
            count = int(input("请输入下载数量 (默认10): ") or "10")
            folder = await downloader.run_download_session("api", api_url, count)
            print(f"下载完成，保存位置: {folder}")
        
        elif choice == "3":
            website_url = input("请输入网站URL: ").strip()
            count = int(input("请输入下载数量 (默认10): ") or "10")
            folder = await downloader.run_download_session("website", website_url, count)
            print(f"下载完成，保存位置: {folder}")
        
        elif choice == "4":
            downloader.start_scheduler()
        
        elif choice == "5":
            print("程序已退出")
            break
        
        else:
            print("无效选择，请重试")

if __name__ == "__main__":
    asyncio.run(main())