#!/usr/bin/env python
# encoding=utf-8
import requests
import re
import codecs
from bs4 import BeautifulSoup
from openpyxl import Workbook
wb = Workbook()
dest_filename = '电影.xlsx'
ws1 = wb.active
ws1.title = "电影top250"

# 添加列标题
ws1['A1'] = '电影名称'
ws1['B1'] = '评价人数'
ws1['C1'] = '评分'
ws1['D1'] = '短评'

DOWNLOAD_URL = 'http://movie.douban.com/top250/'


def download_page(url):
    """获取url地址页面内容"""
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    }
    try:
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()  # 将引发HTTP错误状态码的异常
        return response.content
    except requests.RequestException as e:
        print(f"Error downloading page {url}: {e}")
        return None


def get_li(doc):
    soup = BeautifulSoup(doc, 'html.parser')
    ol = soup.find('ol', class_='grid_view')
    name = []  # 名字
    star_con = []  # 评价人数
    score = []  # 评分
    info_list = []  # 短评
    
    if not ol:
        print("Warning: Could not find movie list on the page")
        return name, star_con, score, info_list, None
    
    for i in ol.find_all('li'):
        try:
            # 获取电影名字
            detail = i.find('div', attrs={'class': 'hd'})
            if not detail:
                continue
            title_span = detail.find('span', attrs={'class': 'title'})
            if not title_span:
                continue
            movie_name = title_span.get_text()
            
            # 获取评分
            rating_span = i.find('span', attrs={'class': 'rating_num'})
            if not rating_span:
                continue
            level_star = rating_span.get_text()
            
            # 获取评价人数
            star = i.find('div', attrs={'class': 'star'})
            star_num = '无评价数据'
            if star:
                star_text = star.find(text=re.compile('评价'))
                if star_text:
                    star_num = star_text.strip()
            
            # 获取短评
            info = i.find('span', attrs={'class': 'inq'})
            if info:
                info_list.append(info.get_text())
            else:
                info_list.append('无')
            
            # 添加到列表
            name.append(movie_name)
            star_con.append(star_num)
            score.append(level_star)
            
        except Exception as e:
            print(f"Error processing movie item: {e}")
            continue
    
    # 获取下一页链接
    next_span = soup.find('span', attrs={'class': 'next'})
    if next_span:
        page = next_span.find('a')
        if page and 'href' in page.attrs:
            return name, star_con, score, info_list, DOWNLOAD_URL + page['href']
    
    return name, star_con, score, info_list, None


def main():
    url = DOWNLOAD_URL
    name = []
    star_con = []
    score = []
    info = []
    page_count = 0
    max_pages = 10  # 限制最大页面数以防止无限循环
    
    print("Starting to scrape Douban Top 250 movies...")
    
    while url and page_count < max_pages:
        print(f"Processing page {page_count + 1}: {url}")
        doc = download_page(url)
        
        if doc is None:
            print("Failed to download page, stopping...")
            break
            
        movie, star, level_num, info_list, next_url = get_li(doc)
        
        if not movie:  # 如果没有获取到电影数据，停止
            print("No movies found on this page, stopping...")
            break
            
        name.extend(movie)
        star_con.extend(star)
        score.extend(level_num)
        info.extend(info_list)
        
        print(f"Found {len(movie)} movies on this page")
        url = next_url
        page_count += 1
    
    print(f"Total movies found: {len(name)}")
    
    if not name:
        print("No movie data to save!")
        return
    
    # 写入Excel文件
    print("Saving to Excel file...")
    for idx, (movie_name, star_num, movie_score, movie_info) in enumerate(zip(name, star_con, score, info), 2):  # 从第2行开始，因为第1行是标题
        ws1[f'A{idx}'] = movie_name
        ws1[f'B{idx}'] = star_num
        ws1[f'C{idx}'] = movie_score
        ws1[f'D{idx}'] = movie_info
    
    try:
        wb.save(filename=dest_filename)
        print(f"Successfully saved {len(name)} movies to {dest_filename}")
    except Exception as e:
        print(f"Error saving file: {e}")


if __name__ == '__main__':
    main()