#!/usr/bin/env python3
"""
TopCV Job Scraper - Optimized 2-Level Version
Scrapes jobs from TopCV: Listing Page -> Job Detail Page (NO Company Page needed)

Features:
- 2-level scraping: Listing Page -> Job Detail Page (faster!)
- 34-column standardized schema (matching ITviec & VietnamWorks)
- Skills merging from multiple sources
- Company info extracted directly from Job Detail page
- Incremental saving after each listing page
- Anti-detection with undetected_chromedriver
- Robust error handling with retries
"""

import time
import logging
import random
import re
import sys
import json
from typing import List, Dict, Optional, Any, Set
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urljoin, urlparse

import pandas as pd
from bs4 import BeautifulSoup
from bs4.element import Tag

# Try to import undetected_chromedriver, fall back to regular selenium
try:
    import undetected_chromedriver as uc
    USE_UNDETECTED = True
except ImportError:
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options
    USE_UNDETECTED = False
    print("⚠️  undetected_chromedriver not found, using regular selenium")

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, WebDriverException

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('topcv_scrape.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("scraper.topcv")

# ==============================================================================
# CONSTANTS & CONFIGURATION
# ==============================================================================

BASE_URL = "https://www.topcv.vn"
LISTING_URL = "https://www.topcv.vn/tim-viec-lam-cong-nghe-thong-tin-cr257"  # IT Software category
JOBS_PER_PAGE = 50

# Standardized 34-column schema
OUTPUT_COLUMNS = [
    'job_id', 'job_title', 'company_name', 'salary', 'location_specific_address',
    'city', 'seniority', 'industry', 'skills', 'years_of_experience',
    'education_level', 'contract_type', 'working_days', 'quantity', 'date_posted',
    'expiry_date', 'probation_period', 'gender_requirement', 'age_requirement',
    'cv_language', 'nationality', 'marital_status', 'job_description',
    'job_requirements', 'benefits', 'top_3_reasons', 'company_type',
    'company_size', 'ot_policy', 'company_rating', 'company_revenue',
    'source', 'source_url', 'scraped_at'
]

# City normalization mapping
CITY_MAPPING = {
    "hồ chí minh": "Ho Chi Minh",
    "ho chi minh": "Ho Chi Minh",
    "hcm": "Ho Chi Minh",
    "tp.hcm": "Ho Chi Minh",
    "tp hcm": "Ho Chi Minh",
    "sài gòn": "Ho Chi Minh",
    "hà nội": "Ha Noi",
    "ha noi": "Ha Noi",
    "hanoi": "Ha Noi",
    "đà nẵng": "Da Nang",
    "da nang": "Da Nang",
    "hải phòng": "Hai Phong",
    "hai phong": "Hai Phong",
    "cần thơ": "Can Tho",
    "can tho": "Can Tho",
    "bình dương": "Binh Duong",
    "binh duong": "Binh Duong",
    "đồng nai": "Dong Nai",
    "dong nai": "Dong Nai",
    "long an": "Long An",
    "bà rịa - vũng tàu": "Ba Ria - Vung Tau",
    "vũng tàu": "Ba Ria - Vung Tau",
    "quảng ninh": "Quang Ninh",
    "bắc ninh": "Bac Ninh",
    "hưng yên": "Hung Yen",
    "thái nguyên": "Thai Nguyen",
    "nghệ an": "Nghe An",
    "thanh hóa": "Thanh Hoa",
    "huế": "Hue",
    "khánh hòa": "Khanh Hoa",
    "nha trang": "Khanh Hoa",
    "bình định": "Binh Dinh",
    "lâm đồng": "Lam Dong",
    "đà lạt": "Lam Dong",
}


# ==============================================================================
# UTILITY FUNCTIONS
# ==============================================================================

def random_delay(min_sec: float = 0.3, max_sec: float = 0.8) -> None:
    """Random delay to mimic human behavior."""
    delay = random.uniform(min_sec, max_sec)
    time.sleep(delay)


def extract_city(location_text: str) -> str:
    """Extract and normalize city name from location text."""
    if not location_text:
        return "N/A"
    
    location_lower = location_text.lower().strip()
    
    # Direct mapping check
    for key, value in CITY_MAPPING.items():
        if key in location_lower:
            return value
    
    # Try to extract city from format "District - City" or "Address, City"
    parts = re.split(r'[-,]', location_text)
    if len(parts) > 1:
        city_part = parts[-1].strip().lower()
        for key, value in CITY_MAPPING.items():
            if key in city_part:
                return value
    
    # Return first recognized city
    return location_text.split(',')[-1].strip() if ',' in location_text else location_text.strip()


def safe_text(element: Optional[Tag], default: str = "N/A") -> str:
    """Safely extract text from BeautifulSoup element."""
    if element:
        text = element.get_text(strip=True)
        return text if text else default
    return default


def clean_html_text(html_content: str) -> str:
    """Convert HTML content to clean text with line breaks preserved."""
    if not html_content:
        return "N/A"
    
    soup = BeautifulSoup(html_content, 'html.parser')
    
    # Replace <li> with bullet points
    for li in soup.find_all('li'):
        li.insert_before('• ')
        li.append('\n')
    
    # Replace <br> and <p> with newlines
    for br in soup.find_all(['br', 'p']):
        br.append('\n')
    
    text = soup.get_text()
    # Clean up multiple newlines
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def parse_date(date_str: str) -> str:
    """Parse Vietnamese date string to ISO format."""
    if not date_str or date_str == "N/A":
        return "N/A"
    
    # Try common formats
    patterns = [
        (r'(\d{2})/(\d{2})/(\d{4})', '%d/%m/%Y'),
        (r'(\d{4})-(\d{2})-(\d{2})', '%Y-%m-%d'),
    ]
    
    for pattern, fmt in patterns:
        match = re.search(pattern, date_str)
        if match:
            try:
                dt = datetime.strptime(match.group(), fmt)
                return dt.strftime('%Y-%m-%d')
            except ValueError:
                continue
    
    return date_str.strip()


def calculate_date_posted(expiry_date: str, days_before: int = 30) -> str:
    """
    Calculate date_posted from expiry_date.
    TopCV jobs typically expire 30 days after posting.
    """
    if not expiry_date or expiry_date == "N/A":
        return "N/A"
    
    try:
        expiry_dt = datetime.strptime(expiry_date, '%Y-%m-%d')
        posted_dt = expiry_dt - pd.Timedelta(days=days_before)
        return posted_dt.strftime('%Y-%m-%d')
    except (ValueError, Exception):
        return "N/A"


def extract_industry_from_categories(skills_list: List[str]) -> str:
    """Extract industry from job categories/skills."""
    industry_keywords = {
        'IT/Software': ['công nghệ thông tin', 'it', 'software', 'phần mềm', 'lập trình', 
                        'developer', 'tester', 'qa', 'devops', 'data', 'ai', 'machine learning'],
        'E-commerce': ['thương mại điện tử', 'e-commerce', 'ecommerce'],
        'Finance/Banking': ['tài chính', 'ngân hàng', 'finance', 'banking', 'fintech'],
        'Marketing/Advertising': ['marketing', 'quảng cáo', 'advertising', 'digital marketing'],
        'Design': ['thiết kế', 'design', 'graphic', 'ui/ux', 'ui ux'],
        'Manufacturing': ['sản xuất', 'manufacturing'],
        'Retail': ['bán lẻ', 'retail'],
        'Healthcare': ['y tế', 'healthcare', 'medical'],
        'Education': ['giáo dục', 'education', 'training'],
        'Telecommunications': ['viễn thông', 'telecom'],
        'Gaming': ['game', 'gaming', 'unity', 'unreal'],
    }
    
    if not skills_list:
        return "N/A"
    
    combined_text = ' '.join(skills_list).lower()
    
    for industry, keywords in industry_keywords.items():
        for keyword in keywords:
            if keyword in combined_text:
                return industry
    
    return "N/A"


def extract_company_type_from_url(company_url: str, company_name: str = "") -> str:
    """Extract company type from company URL or name."""
    if not company_url and not company_name:
        return "N/A"
    
    # Check company name for hints
    name_lower = company_name.lower() if company_name else ""
    
    if any(kw in name_lower for kw in ['japan', 'nhật', 'jsc japan', 'co., ltd']):
        return "Japanese Company"
    if any(kw in name_lower for kw in ['korea', 'hàn quốc', 'korean']):
        return "Korean Company"
    if any(kw in name_lower for kw in ['singapore', 'sg']):
        return "Singapore Company"
    if any(kw in name_lower for kw in ['vietnam', 'việt nam', 'vn', 'tnhh', 'cổ phần']):
        return "Vietnamese Company"
    
    # Check URL for hints
    if company_url:
        url_lower = company_url.lower()
        if '.jp' in url_lower or 'japan' in url_lower:
            return "Japanese Company"
        if '.kr' in url_lower or 'korea' in url_lower:
            return "Korean Company"
        if '.sg' in url_lower:
            return "Singapore Company"
    
    return "N/A"


# ==============================================================================
# WEBDRIVER SETUP
# ==============================================================================

def create_driver() -> Any:
    """Create and configure Chrome WebDriver with anti-detection."""
    logger.info("🚀 Initializing Chrome WebDriver...")
    
    if USE_UNDETECTED:
        options = uc.ChromeOptions()
        options.add_argument('--no-sandbox')
        options.add_argument('--disable-dev-shm-usage')
        options.add_argument('--disable-blink-features=AutomationControlled')
        options.add_argument('--window-size=1920,1080')
        options.add_argument('--lang=vi-VN')
        
        driver = uc.Chrome(options=options)
    else:
        options = Options()
        options.add_argument('--no-sandbox')
        options.add_argument('--disable-dev-shm-usage')
        options.add_argument('--disable-blink-features=AutomationControlled')
        options.add_argument('--window-size=1920,1080')
        options.add_argument('--lang=vi-VN')
        options.add_experimental_option('excludeSwitches', ['enable-automation'])
        options.add_experimental_option('useAutomationExtension', False)
        
        driver = webdriver.Chrome(options=options)
        driver.execute_cdp_cmd('Page.addScriptToEvaluateOnNewDocument', {
            'source': 'Object.defineProperty(navigator, "webdriver", {get: () => undefined})'
        })
    
    driver.implicitly_wait(10)
    logger.info("✅ WebDriver initialized successfully")
    return driver


# ==============================================================================
# LISTING PAGE PARSER
# ==============================================================================

def parse_listing_page(soup: BeautifulSoup) -> List[Dict[str, str]]:
    """Parse job cards from the listing page."""
    jobs = []
    
    # Find all job cards - try multiple selectors
    job_cards = soup.select('div.job-item-search-result')
    
    if not job_cards:
        job_cards = soup.select('[data-job-id]')
    
    if not job_cards:
        job_cards = soup.select('.job-item')
    
    logger.info(f"📄 Found {len(job_cards)} job cards on this page")
    
    for card in job_cards:
        try:
            # Skip suggested/recommended jobs (usually duplicates)
            if 'item_suggest_job' in card.get('class', []):
                continue
            
            # Job ID
            job_id = card.get('data-job-id', '')
            if not job_id:
                continue
            
            # Job title
            title_elem = card.select_one('h3.title > a > span')
            title = safe_text(title_elem, "")
            if not title:
                title_link = card.select_one('h3.title > a')
                title = title_link.get('aria-label', '') if title_link else ""
            
            if not title:
                continue
            
            # Company name
            company_elem = card.select_one('a.company > span.company-name')
            if not company_elem:
                company_elem = card.select_one('a.company')
            company_name = safe_text(company_elem, "N/A")
            
            # Salary
            salary_elem = card.select_one('label.title-salary')
            salary = safe_text(salary_elem, "Thoả thuận")
            
            # Location
            location_elem = card.select_one('label.address > span.city-text')
            if not location_elem:
                location_elem = card.select_one('label.address')
            location = safe_text(location_elem, "")
            
            # Experience
            exp_elem = card.select_one('label.exp > span')
            if not exp_elem:
                exp_elem = card.select_one('label.exp')
            experience = safe_text(exp_elem, "N/A")
            
            # Job URL
            link_elem = card.select_one('h3.title > a')
            job_url = ""
            if link_elem:
                href = link_elem.get('href', '')
                if href:
                    job_url = urljoin(BASE_URL, href)
            
            jobs.append({
                'job_id': job_id,
                'job_title': title,
                'company_name': company_name,
                'salary': salary,
                'location': location,
                'city': extract_city(location),
                'years_of_experience': experience,
                'source_url': job_url,
            })
            
        except Exception as e:
            logger.warning(f"Error parsing job card: {e}")
            continue
    
    return jobs


# ==============================================================================
# JOB DETAIL PAGE PARSER (Includes Company Info Extraction)
# ==============================================================================

def parse_job_detail(soup: BeautifulSoup, job_url: str) -> Dict[str, str]:
    """
    Parse full job details from job detail page.
    Now includes company_size and industry extraction - NO need to visit company page!
    """
    details = {col: "N/A" for col in OUTPUT_COLUMNS}
    details['source'] = 'TopCV'
    details['source_url'] = job_url
    details['scraped_at'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    
    try:
        # Job ID from URL
        match = re.search(r'/(\d+)\.html', job_url)
        if match:
            details['job_id'] = match.group(1)
        
        # Job title
        title_elem = soup.select_one('h1.job-detail__info--title')
        if title_elem:
            details['job_title'] = title_elem.get_text(strip=True)
        
        # Parse info sections (Salary, Location, Experience)
        info_sections = soup.select('.job-detail__info--section')
        for section in info_sections:
            title_elem = section.select_one('.job-detail__info--section-content-title')
            value_elem = section.select_one('.job-detail__info--section-content-value')
            
            if title_elem and value_elem:
                title = safe_text(title_elem).lower()
                value = safe_text(value_elem)
                
                if 'lương' in title or 'salary' in title.lower():
                    details['salary'] = value
                elif 'địa điểm' in title or 'location' in title.lower():
                    details['city'] = extract_city(value)
                elif 'kinh nghiệm' in title or 'experience' in title.lower():
                    details['years_of_experience'] = value
        
        # Deadline/Expiry date
        deadline_elem = soup.select_one('.job-detail__info--deadline-date')
        if deadline_elem:
            details['expiry_date'] = parse_date(safe_text(deadline_elem))
        
        # =====================================================================
        # COMPANY INFO - Extracted directly from Job Detail Page
        # =====================================================================
        
        # Company name
        company_elem = soup.select_one('.job-detail__company--information-item.company-name a.name')
        if company_elem:
            details['company_name'] = safe_text(company_elem)
        
        # Company URL (for type inference)
        company_url = ""
        company_logo = soup.select_one('.job-detail__company--information-item.company-name a.company-logo')
        if company_logo:
            company_url = company_logo.get('href', '')
            if company_url:
                company_url = urljoin(BASE_URL, company_url)
        
        # === COMPANY SIZE - Extract from Job Detail Page ===
        # Method 1: From company info box on job detail page
        company_scale = soup.select_one('.job-detail__company--information-item.company-scale .company-value')
        if company_scale:
            details['company_size'] = safe_text(company_scale)
        
        # Method 2: Look for "Quy mô" text pattern anywhere
        if details['company_size'] == "N/A":
            for elem in soup.select('.company-value, .company-info-value, [class*="scale"], [class*="size"]'):
                text = safe_text(elem)
                if 'nhân viên' in text.lower() or re.search(r'\d+\s*-\s*\d+', text):
                    details['company_size'] = text
                    break
        
        # Method 3: Search in company info section text
        if details['company_size'] == "N/A":
            company_info_section = soup.select_one('.job-detail__company')
            if company_info_section:
                all_text = company_info_section.get_text()
                # Look for patterns like "100-499 nhân viên" or "Quy mô: 500+"
                size_match = re.search(r'(\d+[\s\-]+\d+\s*nhân viên|\d+\+?\s*nhân viên|Quy mô[:\s]+[^\n]+)', all_text, re.IGNORECASE)
                if size_match:
                    details['company_size'] = size_match.group(1).strip()
        
        # === COMPANY TYPE - Infer from company name/URL ===
        details['company_type'] = extract_company_type_from_url(company_url, details.get('company_name', ''))
        
        # Parse general info box (Seniority, Education, Quantity, Contract type)
        general_groups = soup.select('.box-general-group')
        for group in general_groups:
            title_elem = group.select_one('.box-general-group-info-title')
            value_elem = group.select_one('.box-general-group-info-value')
            
            if title_elem and value_elem:
                title = safe_text(title_elem).lower()
                value = safe_text(value_elem)
                
                if 'cấp bậc' in title:
                    details['seniority'] = value
                elif 'học vấn' in title:
                    details['education_level'] = value
                elif 'số lượng' in title:
                    details['quantity'] = value
                elif 'hình thức' in title:
                    details['contract_type'] = value
                elif 'giới tính' in title:
                    details['gender_requirement'] = value
        
        # === SKILLS - Merge from 3 sources ===
        all_skills = []
        
        # Source 1: Danh mục Nghề liên quan (Related categories)
        category_box = soup.select_one('.box-category:has(.box-title:-soup-contains("Danh mục Nghề liên quan"))')
        if category_box:
            tags = category_box.select('.box-category-tags .box-category-tag')
            for tag in tags:
                skill = safe_text(tag)
                if skill and skill != "N/A":
                    all_skills.append(skill)
        
        # Source 2: Kỹ năng cần có (Required skills)
        required_box = soup.select_one('.box-category:has(.box-title:-soup-contains("Kỹ năng cần có"))')
        if required_box:
            tags = required_box.select('.box-category-tags .box-category-tag')
            for tag in tags:
                skill = safe_text(tag)
                if skill and skill != "N/A":
                    all_skills.append(skill)
        
        # Source 3: Kỹ năng nên có (Preferred skills)
        preferred_box = soup.select_one('.box-category:has(.box-title:-soup-contains("Kỹ năng nên có"))')
        if preferred_box:
            tags = preferred_box.select('.box-category-tags .box-category-tag')
            for tag in tags:
                skill = safe_text(tag)
                if skill and skill != "N/A":
                    all_skills.append(skill)
        
        # Remove duplicates while preserving order
        seen = set()
        unique_skills = []
        for skill in all_skills:
            skill_lower = skill.lower()
            if skill_lower not in seen:
                seen.add(skill_lower)
                unique_skills.append(skill)
        
        details['skills'] = ", ".join(unique_skills) if unique_skills else "N/A"
        
        # === INDUSTRY - Extract from categories ===
        details['industry'] = extract_industry_from_categories(unique_skills)
        
        # === JOB DESCRIPTION SECTIONS ===
        
        # Job description
        desc_section = soup.select_one('.job-description__item:has(h3:-soup-contains("Mô tả công việc"))')
        if desc_section:
            content = desc_section.select_one('.job-description__item--content')
            if content:
                details['job_description'] = clean_html_text(str(content))
        
        # Job requirements
        req_section = soup.select_one('.job-description__item:has(h3:-soup-contains("Yêu cầu ứng viên"))')
        if not req_section:
            req_section = soup.select_one('.job-description__item.job-detail-section.requirement')
        if req_section:
            content = req_section.select_one('.job-description__item--content')
            if content:
                details['job_requirements'] = clean_html_text(str(content))
        
        # Benefits
        benefit_section = soup.select_one('.job-description__item:has(h3:-soup-contains("Quyền lợi"))')
        if not benefit_section:
            benefit_section = soup.select_one('.job-description__item.job-detail-section.benefit')
        if benefit_section:
            content = benefit_section.select_one('.job-description__item--content')
            if content:
                details['benefits'] = clean_html_text(str(content))
        
        # Benefit tags (top 3 reasons alternative)
        benefit_tags = soup.select('.job-tags__group:has(.job-tags__group-name:-soup-contains("Quyền lợi")) .job-tags__group-list-tag a.item')
        if benefit_tags:
            reasons = [safe_text(tag) for tag in benefit_tags[:3]]
            details['top_3_reasons'] = "; ".join(reasons) if reasons else "N/A"
        
        # Working location (specific address)
        location_section = soup.select_one('.job-description__item:has(h3:-soup-contains("Địa điểm làm việc"))')
        if location_section:
            content = location_section.select_one('.job-description__item--content')
            if content:
                details['location_specific_address'] = clean_html_text(str(content))
        
        # Working days/time
        time_section = soup.select_one('.job-description__item:has(h3:-soup-contains("Thời gian làm việc"))')
        if time_section:
            content = time_section.select_one('.job-description__item--content')
            if content:
                details['working_days'] = clean_html_text(str(content))
        
        # Fallback: Extract working days from benefit tags
        if details.get('working_days') == "N/A" or not details.get('working_days'):
            working_tags = []
            benefit_tag_items = soup.select('.job-tags__group .job-tags__group-list-tag a.item')
            for tag in benefit_tag_items:
                tag_text = safe_text(tag).lower()
                if any(kw in tag_text for kw in ['thứ 2', 'thứ 6', 'thứ 7', 'chủ nhật', 'weekend', 'nghỉ']):
                    working_tags.append(safe_text(tag))
            if working_tags:
                details['working_days'] = "; ".join(working_tags)
        
        # === CALCULATE date_posted from expiry_date ===
        if details.get('expiry_date') and details['expiry_date'] != "N/A":
            details['date_posted'] = calculate_date_posted(details['expiry_date'], days_before=30)
        
        return details
        
    except Exception as e:
        logger.error(f"Error parsing job detail: {e}")
        return details


# ==============================================================================
# MAIN SCRAPER CLASS (Simplified - No Company Page Scraping)
# ==============================================================================

class TopCVScraper:
    """Optimized 2-level scraper for TopCV job listings."""
    
    def __init__(self, output_dir: Optional[Path] = None, max_pages: int = 100, scraper_id: str = ""):
        """
        Initialize the scraper.
        
        Args:
            output_dir: Directory to save output files
            max_pages: Maximum number of listing pages to scrape
            scraper_id: Unique ID for this scraper instance (for parallel runs)
        """
        self.driver = None
        self.max_pages = max_pages
        self.scraper_id = scraper_id
        self.scraped_job_ids: Set[str] = set()
        self.all_jobs: List[Dict] = []
        
        # Setup output directory
        if output_dir is None:
            folder_name = date.today().strftime('%d%m%Y')
            self.output_dir = Path(f"data/raw/Job_Data/{folder_name}")
        else:
            self.output_dir = Path(output_dir)
        
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        # Add scraper_id to filename for parallel runs
        suffix = f"_{scraper_id}" if scraper_id else ""
        self.output_file = self.output_dir / f"topcv_jobs_{date.today()}{suffix}.csv"
        self.excel_file = self.output_dir / f"topcv_jobs_{date.today()}{suffix}.xlsx"
    
    def start(self) -> None:
        """Start the WebDriver."""
        if not self.driver:
            self.driver = create_driver()
    
    def stop(self) -> None:
        """Stop the WebDriver."""
        if self.driver:
            try:
                self.driver.quit()
            except Exception:
                pass
            self.driver = None
    
    def get_page_source(self, url: str, wait_for: str = None, timeout: int = 10) -> str:
        """Navigate to URL and get page source."""
        try:
            self.driver.get(url)
            random_delay(0.5, 1.0)
            
            # Wait for page to load
            WebDriverWait(self.driver, timeout).until(
                lambda d: d.execute_script('return document.readyState') == 'complete'
            )
            
            if wait_for:
                try:
                    WebDriverWait(self.driver, timeout).until(
                        EC.presence_of_element_located((By.CSS_SELECTOR, wait_for))
                    )
                except TimeoutException:
                    # Try alternative selectors
                    alt_selectors = ['.job-list-search-result', '.box-job-list', '[data-job-id]', '.job-item']
                    for alt in alt_selectors:
                        try:
                            WebDriverWait(self.driver, 3).until(
                                EC.presence_of_element_located((By.CSS_SELECTOR, alt))
                            )
                            break
                        except TimeoutException:
                            continue
            
            # Scroll to load lazy content
            self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            random_delay(0.3, 0.6)
            
            return self.driver.page_source
            
        except Exception as e:
            logger.error(f"Error getting page source: {e}")
            return ""
    
    def scrape_listing_page(self, page_num: int) -> List[Dict]:
        """Scrape a single listing page."""
        url = f"{LISTING_URL}?page={page_num}"
        logger.info(f"📄 Scraping listing page {page_num}: {url}")
        
        html = self.get_page_source(url, wait_for='.job-item-search-result')
        if not html:
            return []
        
        soup = BeautifulSoup(html, 'html.parser')
        jobs = parse_listing_page(soup)
        
        # Filter out already scraped jobs
        new_jobs = []
        for job in jobs:
            if job['job_id'] not in self.scraped_job_ids:
                self.scraped_job_ids.add(job['job_id'])
                new_jobs.append(job)
        
        logger.info(f"✅ Found {len(new_jobs)} new jobs (filtered {len(jobs) - len(new_jobs)} duplicates)")
        return new_jobs
    
    def scrape_job_detail(self, job: Dict) -> Dict:
        """
        Scrape full job details from job detail page.
        Company info is extracted here - NO separate company page visit needed!
        """
        job_url = job.get('source_url', '')
        if not job_url:
            return job
        
        logger.info(f"   📋 {job.get('job_title', 'Unknown')[:50]}...")
        
        try:
            html = self.get_page_source(job_url, wait_for='.job-detail__info--title', timeout=8)
            if not html:
                return job
            
            soup = BeautifulSoup(html, 'html.parser')
            details = parse_job_detail(soup, job_url)
            
            # Merge basic info with details (keep listing page data as fallback)
            for key, value in job.items():
                if key not in details or details.get(key) == "N/A":
                    details[key] = value
            
            return details
            
        except Exception as e:
            logger.warning(f"Error scraping job detail: {e}")
            return job
    
    def save_incremental(self) -> None:
        """Save current results to CSV and Excel."""
        if not self.all_jobs:
            return
        
        df = pd.DataFrame(self.all_jobs)
        
        # Ensure all columns exist
        for col in OUTPUT_COLUMNS:
            if col not in df.columns:
                df[col] = "N/A"
        
        # Reorder columns
        df = df[OUTPUT_COLUMNS]
        
        # Save CSV
        df.to_csv(self.output_file, index=False, encoding='utf-8-sig')
        
        # Save Excel
        try:
            df.to_excel(self.excel_file, index=False, engine='openpyxl')
        except Exception as e:
            logger.warning(f"Could not save Excel file: {e}")
        
        logger.info(f"💾 Saved {len(df)} jobs to {self.output_file}")
    
    def run(self, start_page: int = 1) -> pd.DataFrame:
        """Run the full scraping process."""
        id_str = f" [{self.scraper_id}]" if self.scraper_id else ""
        logger.info("=" * 70)
        logger.info(f"TOPCV SCRAPER{id_str} - 2-Level Optimized Version")
        logger.info(f"   Pages: {start_page} to {self.max_pages}")
        logger.info(f"   Output: {self.output_file}")
        logger.info("=" * 70)
        
        try:
            self.start()
            
            # Initial page load to establish session
            logger.info("🌐 Establishing session...")
            self.driver.get(BASE_URL)
            random_delay(2, 3)
            
            consecutive_empty = 0
            page = start_page
            
            while page <= self.max_pages:
                try:
                    # Scrape listing page
                    jobs = self.scrape_listing_page(page)
                    
                    if not jobs:
                        consecutive_empty += 1
                        if consecutive_empty >= 3:
                            logger.info("No more jobs found, stopping")
                            break
                        page += 1
                        continue
                    
                    consecutive_empty = 0
                    
                    # Scrape detail for each job (NO company page visit!)
                    for i, job in enumerate(jobs):
                        logger.info(f"   [{i+1}/{len(jobs)}] Job {job['job_id']}")
                        
                        detailed_job = self.scrape_job_detail(job)
                        self.all_jobs.append(detailed_job)
                        
                        # Minimal delay between jobs
                        random_delay(0.3, 0.7)
                    
                    # Incremental save after each page
                    self.save_incremental()
                    logger.info(f"📊 Total jobs collected: {len(self.all_jobs)}")
                    
                    page += 1
                    random_delay(1, 2)
                    
                except Exception as e:
                    logger.error(f"Error on page {page}: {e}")
                    page += 1
                    continue
            
            # Final save
            self.save_incremental()
            
            logger.info("=" * 70)
            logger.info(f"✅ SCRAPING COMPLETE!")
            logger.info(f"   Total jobs scraped: {len(self.all_jobs)}")
            logger.info(f"   Output file: {self.output_file}")
            logger.info("=" * 70)
            
            return pd.DataFrame(self.all_jobs)
            
        finally:
            self.stop()


# ==============================================================================
# MAIN ENTRY POINT
# ==============================================================================

def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description='TopCV Scraper - Optimized 2-Level Version')
    parser.add_argument('--pages', type=int, default=50, help='Maximum pages to scrape')
    parser.add_argument('--start', type=int, default=1, help='Starting page number')
    parser.add_argument('--output', type=str, default=None, help='Output directory')
    parser.add_argument('--id', type=str, default="", help='Scraper ID (for parallel runs, e.g., "part1", "part2")')
    
    args = parser.parse_args()
    
    output_dir = Path(args.output) if args.output else None
    
    scraper = TopCVScraper(
        output_dir=output_dir,
        max_pages=args.pages,
        scraper_id=args.id
    )
    
    df = scraper.run(start_page=args.start)
    
    print(f"\n✅ Scraped {len(df)} jobs from TopCV")
    print(f"\n📊 Sample data:")
    print(df.head())
    
    return df


if __name__ == "__main__":
    main()
