#!/usr/bin/env python3

"""
ITviec Job Scraper - Full Version

Scrapes all IT jobs from ITviec.com
Uses undetected-chromedriver for better Cloudflare bypass
Extracts comprehensive data from job preview pane
Saves data after each page to CSV and Excel (only 2 files per day)
"""

import os
import sys
import time
import random
import logging
import re
import json
import hashlib
import pickle
from typing import List, Dict, Optional
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (
    TimeoutException, 
    NoSuchElementException, 
    ElementClickInterceptedException, 
    StaleElementReferenceException
)
from bs4 import BeautifulSoup

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("scraper.itviec.undetected")

# Paths
COOKIE_FILE = Path("config/itviec_cookies_uc.pkl")

# URLs
LOGIN_URL = "https://itviec.com/sign_in"
BASE_URL = "https://itviec.com/it-jobs"


# ==============================================================================
# UTILITY FUNCTIONS
# ==============================================================================

def extract_city(location_str: str) -> str:
    """
    Extract city name from location string.
    Maps various location formats to standard city names.
    """
    if not location_str:
        return ''
    
    location_lower = location_str.lower().strip()
    
    # Comprehensive city mapping
    city_mapping = {
        'Hà Nội': ['ha noi', 'hanoi', 'hà nội', 'hano', 'hn', 'hà-nội'],
        'Hồ Chí Minh': ['ho chi minh', 'hcm', 'saigon', 'sai gon', 'sài gòn', 'tp hcm', 'tp. hcm', 'hồ chí minh', 'tphcm', 'sgn'],
        'Đà Nẵng': ['da nang', 'đà nẵng', 'danang', 'dn'],
        'Cần Thơ': ['can tho', 'cần thơ', 'cantho'],
        'Hải Phòng': ['hai phong', 'hải phòng', 'haiphong', 'hp'],
        'Bình Dương': ['binh duong', 'bình dương', 'binhduong', 'bd'],
        'Đồng Nai': ['dong nai', 'đồng nai', 'dongnai'],
        'Quảng Ninh': ['quang ninh', 'quảng ninh'],
        'Bắc Ninh': ['bac ninh', 'bắc ninh', 'bacninh'],
        'Hưng Yên': ['hung yen', 'hưng yên'],
        'Vũng Tàu': ['vung tau', 'vũng tàu', 'bà rịa'],
        'Huế': ['hue', 'huế', 'thua thien'],
        'Nha Trang': ['nha trang', 'khánh hòa'],
        'Đà Lạt': ['da lat', 'đà lạt', 'lâm đồng'],
    }
    
    for standard_city, variations in city_mapping.items():
        for variation in variations:
            if variation in location_lower:
                return standard_city
    
    # Clean up location string if no match
    location_clean = re.sub(r',\s*(vn|vietnam|việt nam)$', '', location_str, flags=re.IGNORECASE).strip()
    return location_clean if location_clean else location_str


def clean_text(text: str) -> str:
    """Clean and normalize text."""
    if not text:
        return ''
    # Remove extra whitespace
    text = re.sub(r'\s+', ' ', text)
    # Remove leading/trailing whitespace
    text = text.strip()
    return text


def truncate_text(text: str, max_length: int = 5000) -> str:
    """Truncate text to max length."""
    if not text or len(text) <= max_length:
        return text
    return text[:max_length] + '...'


def sanitize_for_excel(text) -> str:
    """
    Remove illegal characters that Excel/openpyxl cannot handle.
    Excel doesn't support control characters (ASCII 0-31 except tab/newline/cr)
    and some other special characters.
    """
    if not isinstance(text, str):
        return text
    
    # Remove control characters except tab (9), newline (10), carriage return (13)
    # These are ASCII 0-8, 11-12, 14-31
    illegal_chars = ''.join(chr(i) for i in range(32) if i not in (9, 10, 13))
    
    # Also remove some other problematic characters
    illegal_chars += '\x7f'  # DEL character
    
    # Create translation table to remove these characters
    for char in illegal_chars:
        text = text.replace(char, '')
    
    # Replace em-dash and other special dashes with regular hyphen
    text = text.replace('—', '-').replace('–', '-')
    
    return text


def sanitize_dataframe_for_excel(df: 'pd.DataFrame') -> 'pd.DataFrame':
    """
    Sanitize all string columns in DataFrame for Excel compatibility.
    """
    df_clean = df.copy()
    for col in df_clean.columns:
        if df_clean[col].dtype == 'object':
            df_clean[col] = df_clean[col].apply(
                lambda x: sanitize_for_excel(x) if isinstance(x, str) else x
            )
    return df_clean


# ==============================================================================
# DRIVER SETUP
# ==============================================================================

def setup_driver(headless: bool = False, use_cookies: bool = True):
    """
    Setup undetected Chrome driver - SIMPLIFIED for better Cloudflare bypass.
    
    Args:
        headless: Run in headless mode (not recommended for login)
        use_cookies: Load saved cookies if available
    
    Returns:
        Chrome driver instance
    """
    print("\n🔧 Đang khởi tạo Chrome driver...", flush=True)
    
    options = uc.ChromeOptions()
    
    if headless:
        options.add_argument("--headless=new")
    
    # Minimal options - let undetected_chromedriver handle anti-detection
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1920,1080")
    options.add_argument("--start-maximized")
    
    try:
        # Create driver with specific Chrome version (142 to match user's browser)
        driver = uc.Chrome(options=options, version_main=142)
        print("  ✅ Chrome driver khởi tạo thành công", flush=True)
    except Exception as e:
        logger.error(f"Failed to create driver with version_main=142: {e}")
        print(f"  ⚠️ Thử lại không chỉ định version...", flush=True)
        try:
            driver = uc.Chrome(options=options)
            print("  ✅ Chrome driver khởi tạo thành công (auto version)", flush=True)
        except Exception as e2:
            logger.error(f"Failed to create driver: {e2}")
            print(f"  ❌ Lỗi: {e2}", flush=True)
            raise
    
    # Load cookies if available
    if use_cookies and COOKIE_FILE.exists():
        try:
            driver.get("https://itviec.com")
            time.sleep(3)
            
            with open(COOKIE_FILE, 'rb') as f:
                cookies = pickle.load(f)
            
            for cookie in cookies:
                try:
                    driver.add_cookie(cookie)
                except Exception as e:
                    logger.debug(f"Failed to add cookie: {e}")
            
            print(f"  📂 Đã load {len(cookies)} cookies từ session trước", flush=True)
        except Exception as e:
            print(f"  ⚠️ Không load được cookies: {e}", flush=True)
    
    driver.set_page_load_timeout(120)
    driver.implicitly_wait(10)
    
    return driver


def save_cookies(driver, filepath: Path = COOKIE_FILE) -> bool:
    """Save cookies to file for future sessions."""
    try:
        filepath.parent.mkdir(parents=True, exist_ok=True)
        cookies = driver.get_cookies()
        with open(filepath, 'wb') as f:
            pickle.dump(cookies, f)
        print(f"  💾 Đã lưu {len(cookies)} cookies", flush=True)
        return True
    except Exception as e:
        logger.warning(f"Failed to save cookies: {e}")
        return False


# ==============================================================================
# CLOUDFLARE BYPASS
# ==============================================================================

def wait_for_cloudflare(driver, max_wait: int = 60) -> bool:
    """
    Wait for Cloudflare challenge to complete.
    
    Args:
        driver: Chrome driver
        max_wait: Maximum seconds to wait
    
    Returns:
        True if Cloudflare passed, False otherwise
    """
    start_time = time.time()
    check_interval = 2
    
    print(f"    ⏳ Đang chờ Cloudflare challenge...", flush=True)
    
    while time.time() - start_time < max_wait:
        try:
            page_source = driver.page_source
            
            # Cloudflare challenge indicators
            cloudflare_indicators = [
                "Just a moment",
                "Verify you are human",
                "Checking your browser",
                "cf-browser-verification",
                "challenges.cloudflare.com",
                "turnstile",
                "Checking if the site connection is secure",
                "Please wait while we verify",
            ]
            
            has_cloudflare = any(indicator.lower() in page_source.lower() for indicator in cloudflare_indicators)
            
            if not has_cloudflare:
                # Check if actual content is loaded
                content_indicators = [
                    "job-card", "it-jobs", "sign_in", "itviec", 
                    "preview-job", "job-listing"
                ]
                if any(ind in page_source.lower() for ind in content_indicators) or len(page_source) > 50000:
                    print(f"    ✅ Cloudflare challenge đã pass!", flush=True)
                    return True
            
            elapsed = int(time.time() - start_time)
            if elapsed % 10 == 0 and elapsed > 0:
                print(f"    ⏳ Vẫn đang chờ... ({elapsed}s/{max_wait}s)", flush=True)
            
            time.sleep(check_interval)
            
        except Exception as e:
            logger.debug(f"Error checking Cloudflare: {e}")
            time.sleep(check_interval)
    
    print(f"    ⚠️ Cloudflare challenge timeout sau {max_wait}s", flush=True)
    return False


def wait_for_page_load(driver, max_wait: int = 60) -> bool:
    """Wait for page to fully load."""
    start = time.time()
    while time.time() - start < max_wait:
        try:
            page = driver.page_source.lower()
            if "just a moment" in page or "checking your browser" in page:
                elapsed = int(time.time() - start)
                if elapsed % 10 == 0 and elapsed > 0:
                    print(f"    ⏳ Đang chờ Cloudflare... ({elapsed}s)", flush=True)
                time.sleep(2)
                continue
            if len(page) > 10000:
                return True
        except:
            pass
        time.sleep(1)
    return False


# ==============================================================================
# LOGIN FUNCTIONS
# ==============================================================================

def check_salary_visible(driver) -> bool:
    """
    Kiểm tra xem lương có hiện không = đã đăng nhập thành công.
    Nếu thấy "Sign in to view salary" => CHƯA đăng nhập!
    
    Returns:
        True if salary is visible (logged in), False otherwise
    """
    try:
        page = driver.page_source
        
        # Indicators that user is NOT logged in
        not_logged_in_indicators = [
            "Sign in to view salary",
            "Đăng nhập để xem mức lương",
            "sign in to view",
            "Login to view salary",
        ]
        
        for text in not_logged_in_indicators:
            if text.lower() in page.lower():
                return False
        
        # Indicators that salary IS visible (user is logged in)
        salary_patterns = [
            r'\$[\d,]+',                      # $1,000
            r'[\d,]+\s*-\s*[\d,]+\s*USD',    # 1,000 - 2,000 USD
            r'[\d,]+\s*triệu',               # 20 triệu
            r"You'll love it",               # Hidden salary text
            r'Gross',                        # Gross salary
            r'Net',                          # Net salary
            r'Upto\s*\$',                    # Upto $X
            r'Up to\s*\$',                   # Up to $X
            r'\d+\s*-\s*\d+\s*million',      # X - Y million
        ]
        
        for pattern in salary_patterns:
            if re.search(pattern, page, re.IGNORECASE):
                return True
        
        return False
        
    except Exception as e:
        logger.debug(f"Error checking salary visibility: {e}")
        return False


# ==============================================================================
# DISABLED: Automated login function (kept for reference)
# ==============================================================================
# def login_automated(driver) -> bool:
#     """
#     DISABLED: Automated login has been disabled.
#     User must login manually to handle CAPTCHAs and other challenges.
#     """
#     pass


def manual_login(driver) -> bool:
    """
    Mở trang login và đợi user đăng nhập thủ công.
    Kiểm tra login bằng việc xem lương có hiện hay không.
    
    NOTE: Automated login has been disabled. User MUST login manually.
    
    Returns:
        True if login successful (salary visible), False otherwise
    """
    print("\n" + "="*70)
    print("🔐 ĐĂNG NHẬP THỦ CÔNG")
    print("="*70)
    
    # First go to homepage and wait for Cloudflare
    print("\n📍 Đang mở trang chủ ITviec...", flush=True)
    driver.get("https://itviec.com")
    
    print("\n" + "="*70)
    print("⏳ NẾU THẤY 'Verifying you are human' - HÃY ĐỢI HOẶC CLICK VÀO NÓ")
    print("="*70)
    print("   Cloudflare đang kiểm tra - thường tự động pass sau vài giây")
    print("   Nếu có checkbox, hãy click vào nó")
    print("="*70)
    
    input("\n👉 Nhấn Enter SAU KHI trang đã load xong (không còn 'Verifying')... ")
    
    # Check if already logged in
    print("\n📍 Đang kiểm tra trạng thái đăng nhập...", flush=True)
    driver.get(BASE_URL)
    time.sleep(5)
    
    if check_salary_visible(driver):
        print("  ✅ Đã đăng nhập! Lương đang hiển thị.", flush=True)
        save_cookies(driver)
        return True
    
    print("  ❌ Chưa đăng nhập (lương chưa hiển thị)", flush=True)
    
    # Open login page
    print("\n📍 Đang mở trang đăng nhập...", flush=True)
    driver.get(LOGIN_URL)
    time.sleep(3)
    
    print("\n" + "="*70)
    print("⚠️  VUI LÒNG ĐĂNG NHẬP THỦ CÔNG TRONG BROWSER!")
    print("="*70)
    print("-"*70)
    print("💡 MẸO: Thử đăng nhập bằng GOOGLE hoặc LINKEDIN")
    print("   (thường bypass được bot detection tốt hơn)")
    print("-"*70)
    print("1. Nếu thấy Cloudflare challenge - đợi hoặc click checkbox")
    print("2. Nhập email và password của bạn")
    print("3. Giải CAPTCHA nếu có")
    print("4. Hoặc click 'Sign in with Google/LinkedIn'")
    print("5. ĐỢI cho đến khi trang chuyển hướng thành công")
    print("6. Sau khi đăng nhập xong, quay lại terminal và nhấn Enter")
    print("="*70)
    
    input("\n👉 Press Enter after you have successfully logged in... ")
    
    # Verify login by checking salary visibility
    print("\n📍 Đang kiểm tra lại trạng thái đăng nhập...", flush=True)
    driver.get(BASE_URL)
    time.sleep(5)
    
    if check_salary_visible(driver):
        print("  ✅✅✅ ĐĂNG NHẬP THÀNH CÔNG! Lương đã hiển thị! ✅✅✅", flush=True)
        save_cookies(driver)
        return True
    else:
        print("  ❌ Vẫn chưa thấy lương. Có thể đăng nhập chưa thành công.", flush=True)
        print("  ⚠️  Tiếp tục cào nhưng sẽ KHÔNG có dữ liệu lương!", flush=True)
        return False


# ==============================================================================
# DATA EXTRACTION
# ==============================================================================

def _find_company_info_value(company_infos, label_text: str) -> str:
    """
    Find a company info value by searching for its label text first,
    then traversing the DOM to find the associated value.
    
    This is more robust than index-based matching.
    """
    if not company_infos:
        return 'N/A'
    
    # Find all small tags that could be labels
    all_smalls = company_infos.find_all('small')
    
    for small in all_smalls:
        text = small.get_text(strip=True).lower()
        if label_text.lower() in text:
            # Found the label, now find the value
            # Strategy 1: Look at the parent's next sibling row for value at same position
            parent_row = small.find_parent(class_='row')
            if parent_row:
                # Find position of this label in its row
                siblings = parent_row.find_all('small', recursive=False)
                # Also check for nested smalls with col class
                if not siblings:
                    siblings = parent_row.select('small.col, small.text-dark-grey')
                
                label_idx = -1
                for idx, sib in enumerate(siblings):
                    if label_text.lower() in sib.get_text(strip=True).lower():
                        label_idx = idx
                        break
                
                if label_idx >= 0:
                    # Find next row (value row)
                    next_row = parent_row.find_next_sibling(class_='row')
                    if next_row:
                        value_smalls = next_row.find_all('small', recursive=False)
                        if not value_smalls:
                            value_smalls = next_row.select('small.col, small.text-it-black')
                        
                        if label_idx < len(value_smalls):
                            value_elem = value_smalls[label_idx]
                            # For country, look for span inside (after flag SVG)
                            if 'country' in label_text.lower():
                                country_span = value_elem.find('span')
                                if country_span:
                                    return clean_text(country_span.get_text(strip=True))
                            return clean_text(value_elem.get_text(strip=True))
    
    return 'N/A'


def _extract_seniority_from_title(title: str) -> str:
    """
    Extract seniority level from job title.
    Prioritizes high-level keywords and captures compound phrases.
    """
    if not title:
        return 'N/A'
    
    # High-priority compound patterns (check these first)
    compound_patterns = [
        r'(Tech\s+Lead(?:\s*/\s*Senior)?)',  # Tech Lead, Tech Lead/Senior
        r'(Senior\s+(?:Tech\s+)?Lead)',       # Senior Lead, Senior Tech Lead
        r'(Engineering\s+Manager)',           # Engineering Manager
        r'(Project\s+Manager)',               # Project Manager
        r'(Product\s+Manager)',               # Product Manager
        r'(Team\s+Lead(?:er)?)',              # Team Lead, Team Leader
        r'((?:VP|Vice\s+President)\s+of)',    # VP of
        r'(Head\s+of\s+\w+)',                 # Head of Engineering
        r'(Director\s+of\s+\w+)',             # Director of Engineering
        r'(Chief\s+\w+\s+Officer)',           # Chief Technology Officer
    ]
    
    for pattern in compound_patterns:
        match = re.search(pattern, title, re.IGNORECASE)
        if match:
            return match.group(1)
    
    # Single keyword patterns (fallback)
    single_keywords = [
        ('Director', r'\bDirector\b'),
        ('Head', r'\bHead\b'),
        ('Chief', r'\bChief\b'),
        ('Lead', r'\bLead\b'),
        ('Manager', r'\bManager\b'),
        ('Principal', r'\bPrincipal\b'),
        ('Staff', r'\bStaff\b'),
        ('Senior', r'\bSenior\b'),
        ('Mid-Level', r'\bMid[-\s]?Level\b'),
        ('Junior', r'\bJunior\b'),
        ('Entry', r'\bEntry[-\s]?Level\b'),
        ('Fresher', r'\bFresher\b'),
        ('Intern', r'\bIntern\b'),
    ]
    
    for keyword, pattern in single_keywords:
        if re.search(pattern, title, re.IGNORECASE):
            return keyword
    
    return 'N/A'


def _extract_education_level(text: str) -> str:
    """
    Extract education level with STRICT validation.
    Returns ONLY short, explicit education requirements.
    """
    if not text:
        return 'N/A'
    
    # Simple, explicit education keywords - just return these if found
    simple_degrees = [
        ("Bachelor's degree", r"Bachelor'?s?\s+(?:degree|or\s+above|of)"),
        ("Master's degree", r"Master'?s?\s+(?:degree|or\s+above|of)"),
        ("PhD", r"\bPh\.?D\.?\b"),
        ("Doctorate", r"\bDoctorate\b"),
        ("BS/MS", r"\b[BM]\.?S\.?\s+(?:in|degree)"),
        ("MBA", r"\bMBA\b"),
        ("University degree", r"University\s+degree"),
        ("College degree", r"College\s+degree"),
        ("Cử nhân", r"Cử\s+nhân"),
        ("Thạc sĩ", r"Thạc\s+sĩ"),
        ("Tiến sĩ", r"Tiến\s+sĩ"),
        ("Đại học", r"Đại\s+học"),
    ]
    
    for label, pattern in simple_degrees:
        if re.search(pattern, text, re.IGNORECASE):
            return label
    
    # Check for "degree in X" pattern
    degree_in_match = re.search(r"degree\s+in\s+(Computer\s+Science|IT|Engineering|Information|Software)", text, re.IGNORECASE)
    if degree_in_match:
        return f"Degree in {degree_in_match.group(1)}"
    
    return 'N/A'


def extract_job_data(preview_soup) -> Dict[str, str]:
    """
    Extract ALL job data from preview pane (div.preview-job-wrapper).
    
    REWRITTEN with robust extraction logic:
    - Company info: Find label by text, traverse DOM for value
    - Seniority: Prioritize job title, capture compound phrases
    - Education: Strict validation, short sentences only
    - Contract type: Only check job title for standalone terms
    """
    # Initialize all fields with defaults
    job_data = {
        'job_title': 'N/A',
        'location_specific_address': 'N/A',
        'city': 'N/A',
        'seniority': 'N/A',
        'company_name': 'N/A',
        'company_size': 'N/A',
        'industry': 'N/A',
        'skills': 'N/A',
        'years_of_experience': 'N/A',
        'job_description': 'N/A',
        'salary': 'N/A',
        'work_mode': 'N/A',
        'education_level': 'N/A',
        'company_type': 'N/A',
        'date_posted': 'N/A',
        'contract_type': 'Full-time',  # Default - only change for explicit indicators
        'benefits': 'N/A',
        'company_rating': 'N/A',
        'company_revenue': 'N/A',
        'ot_policy': 'N/A',
        'job_url': 'N/A',
        'company_url': 'N/A',
        'job_expertise': 'N/A',
        'job_domain': 'N/A',
        'requirements': 'N/A',
        'top_3_reasons': 'N/A',
        'country': 'N/A',
        'working_days': 'N/A',
        'source': 'ITviec',
        'scraped_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }
    
    try:
        # =====================================================================
        # 1. JOB TITLE
        # =====================================================================
        title_h2 = preview_soup.select_one('.preview-job-header h2')
        if title_h2:
            job_data['job_title'] = clean_text(title_h2.get_text(strip=True))
            
            title_link = title_h2.find_parent('a')
            if title_link:
                href = title_link.get('href', '')
                if href:
                    href_clean = href.split('?')[0]
                    job_data['job_url'] = f"https://itviec.com{href_clean}" if href_clean.startswith('/') else href_clean
        
        # =====================================================================
        # 2. SENIORITY - PRIORITIZE JOB TITLE FIRST
        # =====================================================================
        # First try to extract from job title (most reliable)
        if job_data['job_title'] != 'N/A':
            job_data['seniority'] = _extract_seniority_from_title(job_data['job_title'])
        
        # Fallback: Check itags in overview
        if job_data['seniority'] == 'N/A':
            overview_itags = preview_soup.select('.preview-job-overview .itag')
            seniority_keywords = ['Senior', 'Junior', 'Lead', 'Manager', 'Principal', 
                                  'Staff', 'Director', 'Head', 'Chief', 'Mid-Level', 'Entry']
            for itag in overview_itags:
                itag_text = itag.get_text(strip=True)
                for keyword in seniority_keywords:
                    if keyword.lower() in itag_text.lower():
                        job_data['seniority'] = itag_text  # Capture FULL itag text
                        break
                if job_data['seniority'] != 'N/A':
                    break
        
        # =====================================================================
        # 3. CONTRACT TYPE - ONLY CHECK JOB TITLE (avoid false positives)
        # =====================================================================
        title_lower = job_data['job_title'].lower() if job_data['job_title'] != 'N/A' else ''
        
        # Use word boundaries to avoid "internal" matching "intern"
        if re.search(r'\bpart[-\s]?time\b', title_lower):
            job_data['contract_type'] = 'Part-time'
        elif re.search(r'\bfreelance\b', title_lower):
            job_data['contract_type'] = 'Freelance'
        elif re.search(r'\bcontract\b', title_lower) and 'contractor' not in title_lower:
            job_data['contract_type'] = 'Contract'
        elif re.search(r'\binternship\b', title_lower) or re.search(r'\bintern\b', title_lower):
            job_data['contract_type'] = 'Internship'
        # else: remains 'Full-time' (default)
        
        # =====================================================================
        # 4. LOCATION
        # =====================================================================
        map_pin_svg = preview_soup.select_one('.preview-job-overview svg use[href*="map-pin"]')
        if map_pin_svg:
            parent_div = map_pin_svg.find_parent('div')
            if parent_div:
                location_span = parent_div.find('span', class_='text-rich-grey')
                if location_span:
                    job_data['location_specific_address'] = clean_text(location_span.get_text(strip=True))
                    job_data['city'] = extract_city(job_data['location_specific_address'])
        
        # =====================================================================
        # 5. COMPANY NAME
        # =====================================================================
        company_link = preview_soup.select_one('.preview-job-header .text-rich-grey')
        if company_link:
            job_data['company_name'] = clean_text(company_link.get_text(strip=True))
            href = company_link.get('href', '')
            if href:
                href_clean = href.split('?')[0]
                job_data['company_url'] = f"https://itviec.com{href_clean}" if href_clean.startswith('/') else href_clean
        
        # =====================================================================
        # 6. COMPANY INFO - ROBUST DOM TRAVERSAL (not index-based)
        # =====================================================================
        company_infos = preview_soup.select_one('.company-infos')
        if company_infos:
            # Rating
            rating_elem = company_infos.select_one('.h4')
            if rating_elem:
                rating_text = rating_elem.get_text(strip=True)
                if re.match(r'^\d+\.?\d*$', rating_text):
                    job_data['company_rating'] = rating_text
            
            # Find each field by its label text
            job_data['company_size'] = _find_company_info_value(company_infos, 'Company size')
            job_data['industry'] = _find_company_info_value(company_infos, 'Company industry')
            job_data['company_type'] = _find_company_info_value(company_infos, 'Company type')
            job_data['country'] = _find_company_info_value(company_infos, 'Country')
            job_data['working_days'] = _find_company_info_value(company_infos, 'Working days')
            job_data['ot_policy'] = _find_company_info_value(company_infos, 'Overtime')
            
            # Also try "OT policy" variant
            if job_data['ot_policy'] == 'N/A':
                job_data['ot_policy'] = _find_company_info_value(company_infos, 'OT policy')
        
        # =====================================================================
        # 7. SKILLS
        # =====================================================================
        skills_list = []
        skill_itags = preview_soup.select('.preview-job-overview .itag')
        for itag in skill_itags:
            skill_text = itag.get_text(strip=True)
            if skill_text and skill_text not in skills_list:
                if skill_text != job_data['seniority']:
                    skills_list.append(skill_text)
        if skills_list:
            job_data['skills'] = ', '.join(skills_list)
        
        # =====================================================================
        # 8. YEARS OF EXPERIENCE
        # =====================================================================
        job_experiences = preview_soup.select_one('.job-experiences')
        if job_experiences:
            exp_text = job_experiences.get_text()
            exp_patterns = [
                r'(\d+\+?\s*years?\s*(?:of\s*)?(?:experience)?)',
                r'(\d+\s*-\s*\d+\s*years?)',
                r'(\d+\+?\s*năm)',
                r'(at\s*least\s*\d+\s*years?)',
                r'(minimum\s*\d+\s*years?)',
            ]
            for pattern in exp_patterns:
                match = re.search(pattern, exp_text, re.IGNORECASE)
                if match:
                    job_data['years_of_experience'] = clean_text(match.group(0))
                    break
        
        # =====================================================================
        # 9. JOB DESCRIPTION
        # =====================================================================
        job_desc = preview_soup.select_one('.job-description')
        if job_desc:
            desc_content = job_desc.select_one('.paragraph')
            if desc_content:
                job_data['job_description'] = truncate_text(
                    desc_content.get_text(separator='\n', strip=True)
                )
            else:
                h2 = job_desc.find('h2')
                if h2:
                    h2.decompose()
                job_data['job_description'] = truncate_text(
                    job_desc.get_text(separator='\n', strip=True)
                )
        
        # =====================================================================
        # 10. SALARY
        # =====================================================================
        salary_elem = preview_soup.select_one('.preview-job-header .salary')
        if salary_elem:
            salary_text = salary_elem.get_text(strip=True)
            if 'sign in' in salary_text.lower() or 'đăng nhập' in salary_text.lower():
                job_data['salary'] = '⚠️ Cần đăng nhập để xem'
            else:
                job_data['salary'] = clean_text(salary_text)
        
        # =====================================================================
        # 11. WORK MODE
        # =====================================================================
        overview = preview_soup.select_one('.preview-job-overview')
        if overview:
            overview_text = overview.get_text()
            work_modes = ['At office', 'Remote', 'Hybrid', 'Work from home', 'WFH', 'On-site']
            for mode in work_modes:
                if mode.lower() in overview_text.lower():
                    job_data['work_mode'] = mode
                    break
        
        # =====================================================================
        # 12. EDUCATION LEVEL - STRICT EXTRACTION
        # =====================================================================
        if job_experiences:
            exp_full_text = job_experiences.get_text()
            job_data['education_level'] = _extract_education_level(exp_full_text)
        
        # =====================================================================
        # 13. DATE POSTED
        # =====================================================================
        clock_svg = preview_soup.select_one('.preview-job-overview svg use[href*="clock"]')
        if clock_svg:
            parent_div = clock_svg.find_parent('div')
            if parent_div:
                date_span = parent_div.find('span', class_='text-rich-grey')
                if date_span:
                    job_data['date_posted'] = clean_text(date_span.get_text(strip=True))
        
        # =====================================================================
        # 14. BENEFITS
        # =====================================================================
        benefits_parts = []
        reasons = preview_soup.select_one('.reasons-join-us')
        if reasons:
            items = reasons.select('li')
            if items:
                reasons_text = ' | '.join([li.get_text(strip=True) for li in items])
                benefits_parts.append(reasons_text)
                job_data['top_3_reasons'] = reasons_text
        
        love_working = preview_soup.select_one('.job-why-love-working')
        if love_working:
            love_content = love_working.select_one('.paragraph')
            if love_content:
                benefits_parts.append(love_content.get_text(separator='\n', strip=True))
        
        if benefits_parts:
            job_data['benefits'] = truncate_text('\n---\n'.join(benefits_parts), 3000)
        
        # =====================================================================
        # 15. JOB EXPERTISE & DOMAIN
        # =====================================================================
        if overview:
            expertise_label = overview.find(string=re.compile('Job Expertise', re.IGNORECASE))
            if expertise_label:
                parent = expertise_label.find_parent('div')
                if parent:
                    next_div = parent.find_next_sibling('div')
                    if next_div:
                        itag = next_div.select_one('.itag')
                        if itag:
                            job_data['job_expertise'] = itag.get_text(strip=True)
                            if job_data['seniority'] == 'N/A':
                                job_data['seniority'] = job_data['job_expertise']
            
            domain_label = overview.find(string=re.compile('Job Domain', re.IGNORECASE))
            if domain_label:
                parent = domain_label.find_parent('div')
                if parent:
                    next_div = parent.find_next_sibling('div')
                    if next_div:
                        domains = [d.get_text(strip=True) for d in next_div.select('.itag')]
                        if domains:
                            job_data['job_domain'] = ', '.join(domains)
        
        # =====================================================================
        # 16. REQUIREMENTS
        # =====================================================================
        if job_experiences:
            req_content = job_experiences.select_one('.paragraph')
            if req_content:
                job_data['requirements'] = truncate_text(
                    req_content.get_text(separator='\n', strip=True)
                )
        
    except Exception as e:
        logger.error(f"Lỗi trích xuất dữ liệu: {e}")
        import traceback
        traceback.print_exc()
    
    return job_data


# ==============================================================================
# SCRAPING FUNCTIONS
# ==============================================================================

def get_total_pages(driver) -> int:
    """Get total number of pages from pagination."""
    try:
        soup = BeautifulSoup(driver.page_source, 'html.parser')
        pages = []
        
        # Find all pagination links
        for link in soup.find_all('a', href=re.compile(r'\?page=\d+')):
            match = re.search(r'page=(\d+)', link.get('href', ''))
            if match:
                pages.append(int(match.group(1)))
        
        return max(pages) if pages else 1
    except Exception as e:
        logger.error(f"Error getting total pages: {e}")
        return 1


def scrape_page(driver, page_num: int) -> List[Dict[str, str]]:
    """
    Cào tất cả jobs từ 1 trang.
    Click vào từng job card để load preview pane, sau đó parse.
    
    Args:
        driver: Chrome driver
        page_num: Page number (1-based)
    
    Returns:
        List of job dictionaries
    """
    jobs = []
    
    # Navigate to page
    url = BASE_URL if page_num == 1 else f"{BASE_URL}?page={page_num}"
    print(f"\n  🔗 {url}", flush=True)
    
    driver.get(url)
    time.sleep(3)
    wait_for_page_load(driver, 30)
    time.sleep(2)
    
    # Find job cards with multiple selectors
    card_selectors = [
        "div.job-card",
        "div[class*='job-card']",
        "div[data-search--job-selection-job-slug-value]",
        ".job-card-wrapper",
    ]
    
    cards = []
    for selector in card_selectors:
        cards = driver.find_elements(By.CSS_SELECTOR, selector)
        if cards:
            print(f"    📋 Tìm thấy {len(cards)} jobs (selector: {selector})", flush=True)
            break
    
    if not cards:
        print("    ⚠️ Không tìm thấy job cards!", flush=True)
        # Save page for debugging
        with open(f"debug_page_{page_num}.html", "w", encoding="utf-8") as f:
            f.write(driver.page_source)
        return jobs
    
    num_cards = len(cards)
    
    # Process each job card
    for idx in range(1, num_cards + 1):
        try:
            # Re-find cards to avoid stale element
            cards = driver.find_elements(By.CSS_SELECTOR, "div.job-card, div[class*='job-card']")
            if idx > len(cards):
                print(f"    [{idx}/{num_cards}] ⚠️ Card không còn tồn tại", flush=True)
                continue
            
            card = cards[idx - 1]
            
            # Scroll to card and click
            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", card)
            time.sleep(0.3)
            
            try:
                card.click()
            except ElementClickInterceptedException:
                driver.execute_script("arguments[0].click();", card)
            except Exception as e:
                logger.debug(f"Click error: {e}")
                driver.execute_script("arguments[0].click();", card)
            
            # Wait for preview pane to load
            time.sleep(1.5)
            
            # Find preview pane
            preview = None
            for _ in range(10):
                try:
                    preview = driver.find_element(By.CSS_SELECTOR, ".preview-job-wrapper")
                    if preview and preview.is_displayed():
                        break
                except NoSuchElementException:
                    time.sleep(0.3)
            
            if not preview:
                print(f"    [{idx}/{num_cards}] ⚠️ Không có preview pane", flush=True)
                continue
            
            # Parse preview and extract data
            preview_html = preview.get_attribute('outerHTML')
            preview_soup = BeautifulSoup(preview_html, 'html.parser')
            job_data = extract_job_data(preview_soup)
            
            # Add to list if valid
            if job_data['job_title'] != 'N/A':
                jobs.append(job_data)
                
                # Display progress
                title_short = job_data['job_title'][:35] + '...' if len(job_data['job_title']) > 35 else job_data['job_title']
                salary_short = job_data['salary'][:20] + '...' if len(job_data['salary']) > 20 else job_data['salary']
                print(f"    [{idx}/{num_cards}] ✅ {title_short:38} | 💰 {salary_short}", flush=True)
            else:
                print(f"    [{idx}/{num_cards}] ⚠️ Không có job title", flush=True)
            
            # Small delay between jobs
            time.sleep(random.uniform(0.3, 0.6))
            
        except StaleElementReferenceException:
            print(f"    [{idx}/{num_cards}] ⚠️ Stale element, bỏ qua", flush=True)
        except Exception as e:
            print(f"    [{idx}/{num_cards}] ❌ Lỗi: {str(e)[:40]}", flush=True)
            logger.debug(f"Error processing card {idx}: {e}")
    
    print(f"    ✅ Đã cào {len(jobs)} jobs từ trang {page_num}", flush=True)
    return jobs


# ==============================================================================
# DATA SAVING
# ==============================================================================

def save_data(df: pd.DataFrame, output_dir: Path):
    """
    Lưu/Cập nhật 2 file duy nhất: CSV và Excel.
    File được ghi đè mỗi lần để backup sau mỗi trang.
    
    Args:
        df: DataFrame to save
        output_dir: Output directory
    """
    today = date.today().isoformat()
    
    # Chỉ có 2 file duy nhất cho ngày
    csv_file = output_dir / f"itviec_{today}.csv"
    xlsx_file = output_dir / f"itviec_{today}.xlsx"
    
    # Ghi CSV (không cần sanitize)
    df.to_csv(csv_file, index=False, encoding='utf-8-sig')
    
    # Ghi Excel (cần sanitize để tránh IllegalCharacterError)
    try:
        df_excel = sanitize_dataframe_for_excel(df)
        df_excel.to_excel(xlsx_file, index=False, engine='openpyxl')
    except Exception as e:
        logger.warning(f"Không thể lưu Excel: {e}. Chỉ lưu CSV.")
    
    print(f"  💾 Cập nhật: {csv_file.name} ({len(df)} jobs)", flush=True)


# ==============================================================================
# MAIN FUNCTION
# ==============================================================================

def main():
    """Main scraping function."""
    today = date.today()
    
    # Create output directory
    output_dir = Path(f"data/raw/Job_Data/{today.strftime('%d%m%Y')}")
    output_dir.mkdir(parents=True, exist_ok=True)
    
    print("\n" + "="*70)
    print("🚀 ITviec Job Scraper - Full Version")
    print(f"📅 Ngày: {today.strftime('%d/%m/%Y')}")
    print(f"📁 Output: {output_dir}")
    print("="*70)
    
    driver = None
    all_jobs = []
    
    try:
        # Step 1: Setup driver (simplified for better Cloudflare bypass)
        driver = setup_driver(headless=False, use_cookies=True)
        
        # Step 2: Login (manual if needed)
        logged_in = manual_login(driver)
        
        if not logged_in:
            print("\n⚠️ CẢNH BÁO: Chưa đăng nhập thành công - sẽ KHÔNG có dữ liệu LƯƠNG!")
            cont = input("Tiếp tục cào không? (y/n): ").strip().lower()
            if cont != 'y':
                print("Đã thoát.")
                return
        
        # Step 3: Get total pages
        print("\n📊 Đang kiểm tra số trang...", flush=True)
        driver.get(BASE_URL)
        time.sleep(3)
        wait_for_page_load(driver, 30)
        
        total_pages = get_total_pages(driver)
        print(f"  📊 Tổng số trang: {total_pages}", flush=True)
        
        # Save cookies after successful navigation
        save_cookies(driver)
        
        # Step 4: Ask start page and how many pages to scrape
        print(f"\n❓ Bắt đầu từ trang nào? (1-{total_pages})")
        try:
            start_page = int(input("Nhập trang bắt đầu (mặc định 1): ").strip() or "1")
            start_page = min(max(1, start_page), total_pages)
        except ValueError:
            start_page = 1
        
        print(f"\n❓ Cào đến trang nào? ({start_page}-{total_pages})")
        try:
            end_page = int(input(f"Nhập trang kết thúc (mặc định {total_pages}): ").strip() or str(total_pages))
            end_page = min(max(start_page, end_page), total_pages)
        except ValueError:
            end_page = total_pages
        
        num_pages = end_page - start_page + 1
        print(f"\n🔄 Sẽ cào từ trang {start_page} đến trang {end_page} ({num_pages} trang)")
        
        # Step 5: Scrape pages
        start_time = datetime.now()
        
        for page_num in range(start_page, end_page + 1):
            print(f"\n{'='*70}")
            print(f"📄 TRANG {page_num}/{end_page} (đang cào trang {page_num - start_page + 1}/{num_pages})")
            print("="*70)
            
            # Scrape this page
            page_jobs = scrape_page(driver, page_num)
            all_jobs.extend(page_jobs)
            
            # Save/update after each page (backup)
            if all_jobs:
                df = pd.DataFrame(all_jobs)
                save_data(df, output_dir)
            
            # Progress info
            elapsed = (datetime.now() - start_time).total_seconds()
            print(f"\n  📊 Tổng cộng: {len(all_jobs)} jobs | Thời gian: {int(elapsed/60)}m {int(elapsed%60)}s", flush=True)
            
            # Delay between pages
            if page_num < end_page:
                delay = random.uniform(2, 4)
                print(f"  ⏳ Đợi {delay:.1f}s trước trang tiếp...", flush=True)
                time.sleep(delay)
        
        # Step 6: Final save and summary
        if all_jobs:
            df = pd.DataFrame(all_jobs)
            save_data(df, output_dir)
            
            today_str = date.today().isoformat()
            
            print(f"\n{'='*70}")
            print(f"✅ HOÀN THÀNH!")
            print(f"📊 Tổng cộng: {len(all_jobs)} jobs")
            print(f"💾 File CSV: {output_dir}/itviec_{today_str}.csv")
            print(f"💾 File Excel: {output_dir}/itviec_{today_str}.xlsx")
            print("="*70)
            
            # Show sample data
            print("\n📋 Mẫu dữ liệu (5 jobs đầu):")
            print("-"*70)
            for i, (_, row) in enumerate(df.head(5).iterrows(), 1):
                title = str(row.get('job_title', ''))[:30]
                company = str(row.get('company_name', ''))[:15]
                salary = str(row.get('salary', ''))[:20]
                print(f"  {i}. {title:30} | {company:15} | 💰 {salary}")
            
            # Salary statistics
            has_salary = df['salary'].apply(
                lambda x: x != 'N/A' and 'Cần đăng nhập' not in str(x) and x != '' and 'Sign in' not in str(x)
            )
            salary_count = has_salary.sum()
            salary_pct = salary_count / len(df) * 100 if len(df) > 0 else 0
            
            print(f"\n📊 Thống kê lương:")
            print(f"  - Có lương: {salary_count}/{len(df)} ({salary_pct:.1f}%)")
            
            if salary_pct < 50:
                print("  ⚠️ Tỷ lệ có lương thấp - có thể chưa đăng nhập thành công!")
        else:
            print("\n❌ Không cào được dữ liệu nào!")
    
    except KeyboardInterrupt:
        print("\n\n⚠️ Đã dừng bởi user (Ctrl+C)")
        if all_jobs:
            df = pd.DataFrame(all_jobs)
            save_data(df, output_dir)
            print(f"💾 Đã lưu {len(all_jobs)} jobs trước khi dừng")
    
    except Exception as e:
        print(f"\n❌ Lỗi nghiêm trọng: {e}")
        import traceback
        traceback.print_exc()
        if all_jobs:
            df = pd.DataFrame(all_jobs)
            save_data(df, output_dir)
            print(f"💾 Đã lưu {len(all_jobs)} jobs trước khi lỗi")
    
    finally:
        if driver:
            try:
                driver.quit()
                print("\n🔒 Đã đóng browser")
            except:
                pass


if __name__ == "__main__":
    main()
