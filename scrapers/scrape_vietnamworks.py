#!/usr/bin/env python3
"""
VietnamWorks Job Scraper - Production Version
Scrapes IT jobs from VietnamWorks (category g=5)
Uses Selenium to handle dynamic loading + BeautifulSoup for parsing

Output schema matches ITviec for easy merging.
Features:
- Page-by-page incremental saving (data saved after EACH page)
- Robust error handling with retries
- Anti-detection measures
- Deduplication
"""

import time
import logging
import random
import re
import sys
import json
from typing import List, Dict, Optional, Any, Tuple
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from bs4 import BeautifulSoup
from bs4.element import Tag

# Configure logging
logger = logging.getLogger("scraper.vietnamworks")

# ==============================================================================
# CONSTANTS & CONFIGURATION
# ==============================================================================

BASE_URL = "https://www.vietnamworks.com"
LISTING_URL = "https://www.vietnamworks.com/viec-lam"
DEFAULT_CATEGORY = "5"  # IT Software category
JOBS_PER_PAGE = 20  # Approximate jobs per page

# Label mappings: Vietnamese label -> output field name
# Maps sidebar labels to CSV column names (34 columns total)
LABEL_MAPPING = {
    "NGÀY ĐĂNG": "date_posted",
    "CẤP BẬC": "seniority",
    "NGÀNH NGHỀ": "industry",
    "KỸ NĂNG": "skills",
    # "LĨNH VỰC" removed - not in required 34 columns
    "SỐ NĂM KINH NGHIỆM TỐI THIỂU": "years_of_experience",
    "TRÌNH ĐỘ HỌC VẤN TỐI THIỂU": "education_level",
    "LOẠI HÌNH LÀM VIỆC": "contract_type",
    "NGÀY LÀM VIỆC": "working_days",
    "QUỐC TỊCH": "nationality",
    "NGÔN NGỮ TRÌNH BÀY HỒ SƠ": "cv_language",
    "SỐ LƯỢNG TUYỂN": "quantity",
    "SỐ LƯỢNG TUYỂN DỤNG": "quantity",
    "GIỚI TÍNH": "gender_requirement",
    "ĐỘ TUỔI": "age_requirement",
    "ĐỘ TUỔI MONG MUỐN": "age_requirement",
    "TÌNH TRẠNG HÔN NHÂN": "marital_status",
    "THỜI GIAN THỬ VIỆC": "probation_period",
}

# City normalization mapping
CITY_MAPPING = {
    "hồ chí minh": "Ho Chi Minh",
    "ho chi minh": "Ho Chi Minh",
    "hcm": "Ho Chi Minh",
    "tp.hcm": "Ho Chi Minh",
    "tp hcm": "Ho Chi Minh",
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
}


# ==============================================================================
# UTILITY FUNCTIONS
# ==============================================================================

def clean_text(text: str) -> str:
    """Clean text by removing excess whitespace and normalizing."""
    if not text:
        return ""
    text = re.sub(r'[\n\t\r]+', ' ', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()


def extract_city(location: str) -> str:
    """Extract and normalize city name from location string."""
    if not location:
        return "N/A"
    
    location_lower = location.lower()
    
    for key, normalized in CITY_MAPPING.items():
        if key in location_lower:
            return normalized
    
    parts = location.split(',')
    if parts:
        return parts[0].strip()
    
    return "N/A"


def _safe_text(element, default: str = "") -> str:
    """Safely extract text from BeautifulSoup element."""
    if element:
        text = element.get_text(strip=True)
        return clean_text(text) if text else default
    return default


def _random_delay(min_sec: float = 0.3, max_sec: float = 0.6):
    """Random delay to mimic human behavior. Optimized for speed."""
    delay = random.uniform(min_sec, max_sec)
    time.sleep(delay)


# ==============================================================================
# SELENIUM DRIVER SETUP
# ==============================================================================

def setup_driver(headless: bool = True) -> webdriver.Chrome:
    """Setup Chrome driver with anti-detection measures and memory optimization."""
    options = Options()
    
    if headless:
        options.add_argument("--headless=new")
    
    # Basic options
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--window-size=1920,1080")
    options.add_argument("--start-maximized")
    
    # =========================================================================
    # MEMORY OPTIMIZATION OPTIONS (Tối ưu bộ nhớ)
    # =========================================================================
    options.add_argument("--disable-gpu")  # Disable GPU acceleration
    options.add_argument("--disable-extensions")  # Disable extensions
    options.add_argument("--disable-plugins")  # Disable plugins
    options.add_argument("--disable-images")  # Disable image loading (faster)
    options.add_argument("--disable-javascript-harmony-shipping")
    options.add_argument("--disable-background-networking")
    options.add_argument("--disable-default-apps")
    options.add_argument("--disable-sync")
    options.add_argument("--disable-translate")
    options.add_argument("--disable-background-timer-throttling")
    options.add_argument("--disable-renderer-backgrounding")
    options.add_argument("--disable-backgrounding-occluded-windows")
    options.add_argument("--metrics-recording-only")
    options.add_argument("--mute-audio")
    options.add_argument("--no-first-run")
    options.add_argument("--safebrowsing-disable-auto-update")
    
    # Memory limits
    options.add_argument("--js-flags=--max-old-space-size=512")  # Limit JS heap
    options.add_argument("--renderer-process-limit=2")  # Limit renderer processes
    
    # User agent
    options.add_argument(
        "--user-agent=Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )
    
    # Disable automation detection
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option('useAutomationExtension', False)
    
    # Disable logging to reduce overhead
    options.add_experimental_option('excludeSwitches', ['enable-logging'])
    
    # Page load strategy
    try:
        options.page_load_strategy = "eager"
    except Exception:
        pass
    
    driver = webdriver.Chrome(options=options)
    
    # Anti-detection scripts
    driver.execute_cdp_cmd('Network.setUserAgentOverride', {
        "userAgent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                     "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    })
    driver.execute_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
    )
    
    # Set timeouts - optimized for speed
    driver.set_page_load_timeout(30)  # Reduced for faster failure detection
    driver.implicitly_wait(3)  # Reduced implicit wait
    
    return driver


# ==============================================================================
# CONTENT EXPANSION FUNCTIONS
# ==============================================================================

def expand_hidden_content(driver) -> int:
    """
    Click all 'Xem thêm' / 'View more' buttons to expand hidden content.
    
    VietnamWorks hides long text (Benefits, Job Description, Skills list)
    behind these buttons. We need to click them to get full content.
    
    Args:
        driver: Selenium WebDriver instance
    
    Returns:
        Number of buttons successfully clicked
    """
    # Patterns to match expand buttons (Vietnamese and English)
    EXPAND_PATTERNS = [
        'xem thêm',
        'view more', 
        'hiển thị đầy đủ',
        'đọc tiếp',
        'show more',
        'xem tất cả',
        'see more',
        'read more',
        'hiển thị thêm',
        'mở rộng',
        'expand',
        # VietnamWorks specific patterns
        'xem đầy đủ mô tả công việc',
        'xem đầy đủ',
        'xem mô tả đầy đủ',
        'xem đầy đủ yêu cầu công việc',
        'xem đầy đủ yêu cầu',
        'xem đầy đủ mô tả',
        'full description',
        'view full',
        'xem chi tiết',
        'view details',
    ]
    
    clicked_count = 0
    
    # Strategy 1: Find elements by XPath containing text (case-insensitive)
    for pattern in EXPAND_PATTERNS:
        try:
            # XPath for elements containing the text (case-insensitive via translate)
            xpath = (
                f"//*[contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZÀÁẢÃẠÂẦẤẨẪẬĂẰẮẲẴẶÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴĐ', "
                f"'abcdefghijklmnopqrstuvwxyzàáảãạâầấẩẫậăằắẳẵặèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ'), "
                f"'{pattern}')]"
            )
            elements = driver.find_elements(By.XPATH, xpath)
            
            for elem in elements:
                try:
                    # Check if element is visible and clickable
                    if elem.is_displayed() and elem.is_enabled():
                        # Scroll element into view
                        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", elem)
                        time.sleep(0.2)
                        
                        # Try clicking
                        try:
                            elem.click()
                            clicked_count += 1
                            time.sleep(0.3)  # Wait for content to expand
                        except:
                            # If regular click fails, try JavaScript click
                            driver.execute_script("arguments[0].click();", elem)
                            clicked_count += 1
                            time.sleep(0.3)
                            
                except Exception:
                    # Element might have become stale or non-clickable
                    continue
                    
        except Exception:
            continue
    
    # Strategy 2: Find buttons/links with aria-expanded="false"
    try:
        collapsed_elements = driver.find_elements(By.CSS_SELECTOR, '[aria-expanded="false"]')
        for elem in collapsed_elements:
            try:
                if elem.is_displayed() and elem.is_enabled():
                    text = elem.text.lower()
                    # Only click if it looks like an expand button
                    if any(p in text for p in EXPAND_PATTERNS) or len(text) < 20:
                        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", elem)
                        time.sleep(0.1)
                        try:
                            elem.click()
                            clicked_count += 1
                            time.sleep(0.3)
                        except:
                            driver.execute_script("arguments[0].click();", elem)
                            clicked_count += 1
                            time.sleep(0.3)
            except Exception:
                continue
    except Exception:
        pass
    
    # Strategy 3: Find common CSS classes for expand buttons
    expand_selectors = [
        '.show-more',
        '.view-more', 
        '.read-more',
        '.expand-btn',
        '.btn-expand',
        '.see-more',
        '[class*="show-more"]',
        '[class*="view-more"]',
        '[class*="expand"]',
        '[class*="read-more"]',
        'button[class*="more"]',
        'a[class*="more"]',
    ]
    
    for selector in expand_selectors:
        try:
            elements = driver.find_elements(By.CSS_SELECTOR, selector)
            for elem in elements:
                try:
                    if elem.is_displayed() and elem.is_enabled():
                        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", elem)
                        time.sleep(0.1)
                        try:
                            elem.click()
                            clicked_count += 1
                            time.sleep(0.3)
                        except:
                            driver.execute_script("arguments[0].click();", elem)
                            clicked_count += 1
                            time.sleep(0.3)
                except Exception:
                    continue
        except Exception:
            continue
    
    return clicked_count


# ==============================================================================
# HTML PARSING FUNCTIONS
# ==============================================================================

def parse_json_ld(soup: BeautifulSoup) -> Dict[str, Any]:
    """Extract structured data from JSON-LD script tag."""
    result = {}
    
    json_ld_script = soup.find('script', {'type': 'application/ld+json'})
    if not isinstance(json_ld_script, Tag):
        return result
    
    content_node = json_ld_script.string
    if content_node is None:
        return result
    
    try:
        json_data = json.loads(str(content_node))
        
        # Job title
        result['job_title'] = json_data.get('title', '')
        
        # Description (HTML content)
        result['description_html'] = json_data.get('description', '')
        
        # Date posted
        date_posted = json_data.get('datePosted', '')
        if date_posted:
            try:
                dt = datetime.fromisoformat(date_posted.replace('Z', '+00:00'))
                result['date_posted'] = dt.strftime('%d/%m/%Y')
            except:
                result['date_posted'] = date_posted
        
        # Expiry date
        valid_through = json_data.get('validThrough', '')
        if valid_through:
            try:
                dt = datetime.fromisoformat(valid_through.replace('Z', '+00:00'))
                result['expiry_date'] = dt.strftime('%d/%m/%Y')
            except:
                result['expiry_date'] = valid_through
        
        # Employment type
        emp_type = json_data.get('employmentType', '')
        if emp_type:
            type_mapping = {
                'FULL_TIME': 'Toàn thời gian',
                'PART_TIME': 'Bán thời gian',
                'CONTRACT': 'Hợp đồng',
                'TEMPORARY': 'Tạm thời',
                'INTERN': 'Thực tập',
            }
            result['contract_type'] = type_mapping.get(emp_type, emp_type)
        
        # Company info
        hiring_org = json_data.get('hiringOrganization', {})
        if hiring_org:
            result['company_name'] = hiring_org.get('name', '').strip()
            result['company_logo'] = hiring_org.get('logo', '')
            result['company_url'] = hiring_org.get('sameAs', '')
        
        # Location
        job_location = json_data.get('jobLocation', {})
        if isinstance(job_location, list):
            job_location = job_location[0] if job_location else {}
        
        address = job_location.get('address', {})
        if isinstance(address, dict):
            street = address.get('streetAddress', '')
            locality = address.get('addressLocality', '')
            region = address.get('addressRegion', '')
            
            location_parts = [p for p in [street, locality] if p]
            result['location'] = ', '.join(location_parts)
            result['city_raw'] = locality or region
        
        # Salary
        base_salary = json_data.get('baseSalary', {})
        if base_salary:
            currency = base_salary.get('currency', 'VND')
            value = base_salary.get('value', {})
            
            if isinstance(value, dict):
                salary_val = value.get('value', '')
                min_val = value.get('minValue', '')
                max_val = value.get('maxValue', '')
                
                if salary_val and salary_val != 'Thương lượng':
                    result['salary'] = f"{salary_val} {currency}"
                elif min_val and max_val:
                    result['salary'] = f"{min_val} - {max_val} {currency}"
                elif min_val:
                    result['salary'] = f"{min_val}+ {currency}"
                elif salary_val == 'Thương lượng':
                    result['salary'] = 'Thương lượng'
            elif value:
                result['salary'] = f"{value} {currency}"
        
        # Industry
        result['industry'] = json_data.get('industry', '')
        
        # Skills
        skills = json_data.get('skills', '')
        if skills:
            result['skills'] = skills
        
        # Benefits (HTML)
        result['benefits_html'] = json_data.get('jobBenefits', '')
        
    except json.JSONDecodeError as e:
        logger.warning(f"Failed to parse JSON-LD: {e}")
    except Exception as e:
        logger.warning(f"Error extracting from JSON-LD: {e}")
    
    return result

def parse_job_info_section(soup: BeautifulSoup) -> Dict[str, str]:
    """
    BRUTE FORCE TEXT - Quét văn bản thuần để tìm thông tin việc làm.
    
    CRITICAL FIX: Chỉ quét phần SIDEBAR "Thông tin việc làm" thay vì toàn bộ trang!
    
    Logic:
    1. TÌM CONTAINER: Tìm header "Thông tin việc làm" và lấy container cha
    2. Loại bỏ script/style/noscript trong container
    3. Lấy text từ container thành danh sách chuỗi
    4. Tìm vị trí của label (UPPERCASE) trong danh sách
    5. Lấy chuỗi kế tiếp làm giá trị
    
    Phương pháp này:
    - CÔ LẬP đúng phần job info, tránh lấy nhầm dropdown/menu/footer
    - Bất chấp cấu trúc HTML, miễn text hiện trong sidebar là lấy được
    """
    result = {}
    
    # =========================================================================
    # STEP 1: TÌM CONTAINER "Thông tin việc làm" (Job Information sidebar)
    # =========================================================================
    job_info_container = None
    
    # Strategy 1: Tìm header "Thông tin việc làm" hoặc "Job Information"
    header = soup.find(string=re.compile(r'Thông tin việc làm|Job Information', re.IGNORECASE))
    if header:
        # Đi lên để tìm container cha chứa đủ thông tin
        parent = header.parent
        while parent:
            # Đếm số text strings trong container
            texts = list(parent.stripped_strings)
            # Container hợp lệ có 10-50 text strings (labels + values)
            if 10 <= len(texts) <= 60:
                job_info_container = parent
                break
            parent = parent.parent
    
    # Strategy 2 (fallback): Tìm container có chứa nhiều labels UPPERCASE
    if not job_info_container:
        # Tìm element chứa "NGÀY ĐĂNG" (label phổ biến nhất)
        date_label = soup.find(string=re.compile(r'^NGÀY ĐĂNG$', re.IGNORECASE))
        if date_label:
            parent = date_label.parent
            # Đi lên 5-6 cấp để tìm container
            for _ in range(6):
                if parent and parent.parent:
                    texts = list(parent.stripped_strings)
                    # Kiểm tra có đủ labels không
                    text_upper = [t.upper() for t in texts]
                    label_count = sum(1 for lbl in LABEL_MAPPING.keys() if lbl.upper() in text_upper)
                    if label_count >= 3 and 10 <= len(texts) <= 60:
                        job_info_container = parent
                        break
                    parent = parent.parent
    
    # Strategy 3 (last resort): Dùng toàn bộ trang nhưng giới hạn phạm vi
    if not job_info_container:
        # Tìm div có class chứa "job" và "info" 
        for div in soup.find_all('div', class_=True):
            class_str = ' '.join(div.get('class', []))
            if 'job' in class_str.lower() or 'info' in class_str.lower():
                texts = list(div.stripped_strings)
                if 10 <= len(texts) <= 60:
                    # Kiểm tra có labels không
                    text_upper = ' '.join(texts).upper()
                    if 'NGÀY ĐĂNG' in text_upper or 'CẤP BẬC' in text_upper:
                        job_info_container = div
                        break
    
    # Nếu vẫn không tìm thấy, dùng soup gốc (không khuyến khích)
    if not job_info_container:
        job_info_container = soup
    
    # =========================================================================
    # STEP 2: Tạo bản sao và loại bỏ các thẻ không cần thiết
    # =========================================================================
    soup_copy = BeautifulSoup(str(job_info_container), 'html.parser')
    
    # Loại bỏ các thẻ không chứa nội dung hiển thị
    for tag in soup_copy(['script', 'style', 'noscript', 'meta', 'link', 'svg', 'path']):
        tag.decompose()
    
    # =========================================================================
    # STEP 3: Lấy text từ container
    # =========================================================================
    all_text = [text.strip() for text in soup_copy.stripped_strings if text.strip()]
    
    # Debug log (sẽ hiện trong log khi chạy)
    # logger.debug(f"Job info container has {len(all_text)} text strings")
    # logger.debug(f"First 10 texts: {all_text[:10]}")
    
    # =========================================================================
    # STEP 4: Các giá trị cần bỏ qua
    # =========================================================================
    INVALID_VALUES = [
        'vui lòng chọn',
        'please select',
        'chọn...',
        'select...',
        # giữ lại "không hiển thị" như một giá trị hợp lệ nếu gặp
        'not displayed',
        'xem thêm',
        'xem tất cả',
        'view more',
        'see more',
        '>',  # Navigation arrow
    ]
    
    # =========================================================================
    # STEP 5: Duyệt từng label và tìm giá trị
    # =========================================================================
    for label_key, field_name in LABEL_MAPPING.items():
        found_value = None
        
        # Tìm vị trí label trong danh sách text
        # Ưu tiên tìm EXACT MATCH với UPPERCASE (sidebar thường dùng uppercase)
        for i, text in enumerate(all_text):
            # Kiểm tra exact match (không phân biệt hoa thường)
            if text.upper() == label_key.upper():
                # Lấy chuỗi kế tiếp làm giá trị
                if i + 1 < len(all_text):
                    next_val = all_text[i + 1]
                    
                    # Kiểm tra giá trị có hợp lệ không
                    if next_val and len(next_val) >= 1:
                        # Bỏ qua nếu là placeholder hoặc navigation
                        if any(inv.lower() == next_val.lower() for inv in INVALID_VALUES):
                            continue
                        if any(inv in next_val.lower() for inv in INVALID_VALUES):
                            continue
                        # Bỏ qua nếu là label khác
                        if any(lbl.upper() == next_val.upper() for lbl in LABEL_MAPPING.keys()):
                            continue
                        
                        found_value = next_val
                        break
        
        # Nếu không tìm thấy exact match, thử tìm partial match
        if not found_value:
            for i, text in enumerate(all_text):
                # Kiểm tra label có nằm trong text và text có chứa dấu :
                if label_key.upper() in text.upper() and ':' in text:
                    parts = text.split(':', 1)
                    if len(parts) > 1 and label_key.upper() in parts[0].upper():
                        val = parts[1].strip()
                        if val and len(val) >= 1:
                            if not any(inv in val.lower() for inv in INVALID_VALUES):
                                found_value = val
                                break
        
        # Lưu giá trị
        if found_value:
            result[field_name] = clean_text(found_value)
    
    return result


def parse_job_info_fallback(soup: BeautifulSoup) -> Dict[str, str]:
    """
    Fallback parser that uses regex patterns to find job info anywhere on the page.
    
    This is called when parse_job_info_section doesn't find values.
    It searches the entire page text for common patterns.
    """
    result = {}
    page_text = soup.get_text(separator='\n')
    
    # Pattern mappings: (regex_pattern, field_name, group_index)
    FALLBACK_PATTERNS = [
        # Experience patterns
        (r'(?:Kinh nghiệm|Experience)[:\s]*(\d+[\s\-\+]*(?:đến|to|-)?\s*\d*\s*(?:năm|years?))', 'years_of_experience', 1),
        (r'(?:SỐ NĂM KINH NGHIỆM|Years of Experience)[:\s]*([^\n]+)', 'years_of_experience', 1),
        (r'(\d+\s*(?:\+|-)?\s*(?:năm|years?)\s*(?:kinh nghiệm|experience)?)', 'years_of_experience', 1),
        
        # Education patterns
        (r'(?:Học vấn|Trình độ học vấn|Education)[:\s]*([^\n]+)', 'education_level', 1),
        (r'(?:TRÌNH ĐỘ HỌC VẤN|Education Level)[:\s]*([^\n]+)', 'education_level', 1),
        (r'(Đại học|Cao đẳng|Trung cấp|Thạc sĩ|Tiến sĩ|Bachelor|Master|PhD|College|University)', 'education_level', 1),
        
        # Seniority/Level patterns
        (r'(?:Cấp bậc|Level|Position Level)[:\s]*([^\n]+)', 'seniority', 1),
        (r'(?:CẤP BẬC)[:\s]*([^\n]+)', 'seniority', 1),
        (r'(Nhân viên|Trưởng nhóm|Quản lý|Giám đốc|Senior|Junior|Leader|Manager|Director|Staff|Specialist|Expert)', 'seniority', 1),
        
        # Contract type patterns
        (r'(?:Loại hình|Employment Type|Contract)[:\s]*([^\n]+)', 'contract_type', 1),
        (r'(Toàn thời gian|Bán thời gian|Full[- ]?time|Part[- ]?time|Contract|Hợp đồng|Thực tập|Intern)', 'contract_type', 1),
        
        # Working days patterns
        (r'(?:Ngày làm việc|Working Days)[:\s]*([^\n]+)', 'working_days', 1),
        (r'(Thứ\s*\d+\s*[-–]\s*Thứ\s*\d+|Monday\s*[-–]\s*\w+)', 'working_days', 1),
        
        # Quantity patterns
        (r'(?:Số lượng tuyển|Headcount|Positions?)[:\s]*(\d+)', 'quantity', 1),
        
        # Gender patterns
        (r'(?:Giới tính|Gender)[:\s]*(Nam|Nữ|Male|Female|Không yêu cầu|Any)', 'gender_requirement', 1),
        
        # Age patterns
        (r'(?:Độ tuổi|Age)[:\s]*(\d+\s*[-–]\s*\d+|\d+\+?)', 'age_requirement', 1),

        # Quantity
        (r'(?:Số lượng tuyển(?: dụng)?|Headcount|Positions?)[:\\s]*([\\d]+|Không hiển thị)', 'quantity', 1),

        # Gender
        (r'(?:Giới tính|Gender)[:\\s]*([Nn]am/?[Nn]ữ|Nam|Nữ|Không hiển thị|Không yêu cầu|Any)', 'gender_requirement', 1),

        # Age
        (r'(?:Độ tuổi mong muốn|Độ tuổi|Age)[:\\s]*((?:\\d+[\\-–]\\d+)|(?:\\d+\\+?)|(?:Không hiển thị)|(?:Không yêu cầu))', 'age_requirement', 1),

        # Marital status
        (r'(?:Tình trạng hôn nhân|Marital status)[:\\s]*([A-Za-zÀ-ỹ\\s]+|Không hiển thị)', 'marital_status', 1),

        # Probation
        (r'(?:Thời gian thử việc|Probation)[:\\s]*([^\\n]+)', 'probation_period', 1),

        # Working days
        (r'(?:Ngày làm việc|Working days)[:\\s]*([^\\n]+)', 'working_days', 1),
    ]
    
    for pattern, field_name, group_idx in FALLBACK_PATTERNS:
        if field_name in result:
            continue
        
        match = re.search(pattern, page_text, re.IGNORECASE | re.MULTILINE)
        if match:
            value = match.group(group_idx).strip()
            if value and len(value) >= 1 and len(value) < 200:
                result[field_name] = clean_text(value)
    
    return result


def parse_content_section(soup: BeautifulSoup, header_pattern: str) -> str:
    """
    Parse a content section by header (works for mô tả / yêu cầu).
    - Accepts headers in h1-h4/div/span
    - Stops when encountering another header
    - Skips hidden/expand text
    """
    header = soup.find(
        ['h1', 'h2', 'h3', 'h4', 'div', 'span'],
        string=re.compile(header_pattern, re.IGNORECASE)
    )
    if not header:
        return ""

    content_parts = []

    for sibling in header.find_next_siblings():
        if sibling.name in ['h1', 'h2', 'h3', 'h4']:
            break

        text = sibling.get_text(strip=True)
        if text:
            low = text.lower()
            if any(skip in low for skip in ['xem thêm', 'ẩn bớt', 'mức độ phù hợp']):
                continue
            content_parts.append(text)

    return clean_text(' '.join(content_parts))


def parse_job_requirements_section(soup: BeautifulSoup) -> str:
    """
    Extract the 'Yêu cầu công việc' section (or equivalent).
    Looks for common headers and gathers content in the same block or following siblings until next header.
    Handles VietnamWorks block structure (div.sc-1671001a-4 ... containing h2 and content divs).
    """
    header_patterns = [
        r'Yêu cầu công việc',
        r'Yêu cầu ứng viên',
        r'Job requirements',
        r'Requirements',
        r'What you will need',
    ]

    header = None
    for pat in header_patterns:
        header = soup.find(
            ['h1', 'h2', 'h3', 'h4', 'div', 'span'],
            string=re.compile(pat, re.IGNORECASE)
        )
        if header:
            break

    if not header:
        # Fallback: find any string containing the phrase and use its parent
        candidates = soup.find_all(string=re.compile(r'Yêu cầu công việc|Yêu cầu ứng viên', re.IGNORECASE))
        for cand in candidates:
            if isinstance(cand, str):
                header = cand.parent
                break
        if not header:
            return ""

    # Strategy 1: If header is inside a requirement block div, grab all paragraphs within that block
    block = header.find_parent(['div', 'section'])
    if block:
        texts = []
        # ignore tiny banner lines
        for p in block.find_all(['p', 'li']):
            txt = p.get_text(separator=' ', strip=True)
            if txt and len(txt) > 2:
                low = txt.lower()
                if any(skip in low for skip in ['xem thêm', 'ẩn bớt', 'mức độ phù hợp']):
                    continue
                texts.append(txt)
        if texts:
            return clean_text(' '.join(texts))

    content_parts = []
    for sibling in header.find_next_siblings():
        if sibling.name in ['h1', 'h2', 'h3', 'h4']:
            break
        text = sibling.get_text(separator=' ', strip=True)
        if text:
            low = text.lower()
            if any(skip in low for skip in ['xem thêm', 'ẩn bớt', 'mức độ phù hợp']):
                continue
            content_parts.append(text)

    return clean_text(' '.join(content_parts))


def parse_benefits_section(soup: BeautifulSoup) -> str:
    """Parse the 'Các phúc lợi dành cho bạn' (Benefits) section."""
    benefits_header = soup.find('h2', string=re.compile('phúc lợi', re.IGNORECASE))
    if not benefits_header:
        return ""
    
    benefits = []
    
    # Strategy 1: Look for siblings after the header
    for sibling in benefits_header.find_next_siblings():
        if sibling.name in ['h2', 'h3']:
            break
        text = sibling.get_text(strip=True)
        if text and 'Xem thêm' not in text and 'Ẩn bớt' not in text:
            benefits.append(text)
    
    # Strategy 2: Search for common benefit keywords
    benefit_keywords = [
        'Thưởng', 'Chăm sóc sức khoẻ', 'Đào tạo', 'Du lịch', 'Bảo hiểm',
        'Training', 'Health', 'Birthday', 'Annual', 'Team', 'Bonus',
        'Insurance', 'Holiday', 'Vacation', 'Allowance', 'Party'
    ]
    
    for kw in benefit_keywords:
        elems = soup.find_all(string=re.compile(f'^{re.escape(kw)}', re.IGNORECASE))
        for e in elems:
            parent = e.find_parent()
            if parent:
                text = parent.get_text(strip=True)
                if 5 < len(text) < 100 and 'Xem thêm' not in text:
                    benefits.append(clean_text(text))
    
    # Deduplicate
    seen = set()
    unique_benefits = []
    for b in benefits:
        b_lower = b.lower()
        if b_lower not in seen and b not in ['Xem thêm', 'Ẩn bớt']:
            seen.add(b_lower)
            unique_benefits.append(b)
    
    return ', '.join(unique_benefits[:10])


def parse_keywords(soup: BeautifulSoup) -> str:
    """
    Extract keywords (Từ khoá) chips near the bottom of the page.
    Strategy:
      1) Find a header containing 'Từ khoá'
      2) Collect following links/spans within the same container
    """
    keywords: List[str] = []

    # Primary: look for a header text "Từ khoá"
    import re
    header = soup.find(string=re.compile(r'Từ khoá', re.IGNORECASE))
    if header:
        containers = []
        parent = header.parent
        if parent:
            containers.append(parent)
            if parent.parent:
                containers.append(parent.parent)

        def collect_from_container(node):
            for tag in node.find_all(['a', 'span', 'div']):
                text = tag.get_text(strip=True)
                if text:
                    keywords.append(text)

        for c in containers:
            collect_from_container(c)

        # Also collect from immediate next siblings (chips list)
        sibling = parent.parent.find_next_sibling() if parent and parent.parent else None
        steps = 0
        while sibling and steps < 3:
            collect_from_container(sibling)
            sibling = sibling.find_next_sibling()
            steps += 1
    else:
        # Fallback: gather chips/links near the bottom of the page that look like tags
        chips = soup.find_all('a', href=True)
        for a in chips[-50:]:  # Only scan tail to avoid navbar
            text = a.get_text(strip=True)
            if text and 2 <= len(text) <= 80:
                href = a.get('href', '')
                if '/tim-viec-lam' in href or '/viec-lam-' in href:
                    keywords.append(text)

    # Cleanup
    cleaned = []
    seen = set()
    for kw in keywords:
        kw_clean = clean_text(kw)
        if not kw_clean:
            continue
        low = kw_clean.lower()
        if any(skip in low for skip in ['xem tất cả', 'xem tất', 'tất cả khu vực', 'tìm việc', 'tuyển dụng']):
            continue
        if kw_clean and low not in seen and 2 <= len(kw_clean) <= 80:
            seen.add(kw_clean.lower())
            cleaned.append(kw_clean)

    return ', '.join(cleaned[:15])


def parse_location_section(soup: BeautifulSoup) -> str:
    """Parse the 'Địa điểm làm việc' (Work Location) section."""
    loc_header = soup.find('h2', string=re.compile('Địa điểm làm việc', re.IGNORECASE))
    if not loc_header:
        return ""
    
    parent = loc_header.find_parent('div')
    if not parent:
        return ""
    
    for elem in parent.find_all(['span', 'div', 'p']):
        text = elem.get_text(strip=True)
        if text and 'Địa điểm làm việc' not in text and len(text) > 10:
            if any(indicator in text.lower() for indicator in 
                   ['quận', 'phường', 'đường', 'tầng', 'tp', 'hcm', 'hà nội', 'floor', 'street']):
                return clean_text(text)
    
    return ""


def parse_company_size(soup: BeautifulSoup) -> str:
    """Extract company size from the page."""
    text = soup.get_text()
    
    match = re.search(r'(\d+[\-\+]?\s*(?:đến|-)?\s*\d*\s*nhân viên)', text, re.IGNORECASE)
    if match:
        return clean_text(match.group(1))
    
    match = re.search(r'(\d+[\-\+]?\s*(?:to|-)?\s*\d*\s*employees?)', text, re.IGNORECASE)
    if match:
        return clean_text(match.group(1))
    
    return "N/A"


def parse_expiry_date(soup: BeautifulSoup) -> str:
    """Extract expiry/deadline information."""
    expiry_elem = soup.find(string=re.compile('Hết hạn trong', re.IGNORECASE))
    if expiry_elem:
        return clean_text(expiry_elem)
    return ""


# ==============================================================================
# MAIN SCRAPING FUNCTIONS
# ==============================================================================

def get_total_jobs_count(soup: BeautifulSoup) -> int:
    """Extract total job count from listing page."""
    # Strategy 1: Look for bold/strong elements with job count (most reliable)
    # VietnamWorks shows "**737** việc làm phù hợp"
    for elem in soup.find_all(['strong', 'b', 'span', 'div', 'h1', 'h2']):
        text = elem.get_text(strip=True)
        # Match pattern like "737 việc làm" with reasonable job count (< 10000)
        match = re.search(r'^(\d{1,4})\s*việc làm', text, re.IGNORECASE)
        if match:
            count = int(match.group(1))
            if 1 <= count <= 5000:  # Reasonable range for IT jobs
                return count
    
    # Strategy 2: Search in full text with word boundary
    text = soup.get_text(separator=' ')
    # Look for standalone numbers followed by "việc làm" (not part of larger number)
    matches = re.findall(r'(?<!\d)(\d{1,4})\s*việc làm', text, re.IGNORECASE)
    if matches:
        counts = [int(m) for m in matches if 1 <= int(m) <= 5000]
        if counts:
            return max(counts)
    
    return 0


def scrape_listing_page(driver, page_num: int, category: str, max_reload_attempts: int = 3) -> Tuple[List[Dict], int]:
    """
    Scrape job URLs from a listing page with SMART WAIT + RELOAD STRATEGY.

    Ensures ~50 jobs are loaded before parsing.
    If job count is too low (<20), reload the page to force fresh content.
    """
    jobs: List[Dict] = []
    total_count = 0
    
    # Build URL
    url = f"{LISTING_URL}?g={category}&page={page_num}" if page_num > 1 else f"{LISTING_URL}?g={category}"
    
    # ==========================================================================
    # RELOAD STRATEGY: Reload page if job count is too low
    # ==========================================================================
    MIN_EXPECTED_JOBS = 20  # Minimum jobs expected (reload if below this)
    IDEAL_JOBS = 50  # Ideal number of jobs per page
    
    for reload_attempt in range(max_reload_attempts):
        # Load/Reload page
        try:
            driver.get(url)
            time.sleep(2)  # Reduced from 4s
            
            # Clear browser cache between reloads to get fresh content
            if reload_attempt > 0:
                try:
                    driver.execute_script("window.localStorage.clear();")
                    driver.execute_script("window.sessionStorage.clear();")
                except:
                    pass
                time.sleep(1)
        except Exception as e:
            logger.error(f"Failed to load page {page_num}: {e}")
            if reload_attempt < max_reload_attempts - 1:
                time.sleep(2)
                continue
            return [], 0
        
        # ======================================================================
        # FAST SCROLLING LOGIC (Cuộn nhanh)
        # ======================================================================
        max_scroll_attempts = 15  # Reduced from 30
        last_job_count = 0
        stable_count_patience = 3  # Reduced from 5
        current_patience = 0
        
        for attempt in range(max_scroll_attempts):
            try:
                job_elements = driver.find_elements(By.CSS_SELECTOR, ".block-job-list .view_job_item")
                current_count = len(job_elements)
                
                # Progress in terminal for visibility
                sys.stdout.write(f"\r[Page {page_num}] ⏳ Found {current_count} jobs... (Attempt {attempt + 1})")
                sys.stdout.flush()
                
                if current_count >= IDEAL_JOBS:
                    break
                
                if current_count == last_job_count:
                    current_patience += 1
                    if current_patience >= stable_count_patience:
                        break
                else:
                    current_patience = 0
                
                last_job_count = current_count
                
                # Fast scrolling strategy
                if job_elements:
                    # Scroll to last job element
                    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", job_elements[-1])
                    time.sleep(0.5)  # Reduced from 1.5s
                    
                    # Additional scroll down to trigger lazy load
                    driver.execute_script("window.scrollBy(0, 800);")
                    time.sleep(0.8)  # Reduced from 2s
                else:
                    # No jobs found - scroll to bottom
                    driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                    time.sleep(1.5)  # Reduced from 3s
            
            except Exception as e:
                logger.debug(f"Scroll attempt error: {e}")
                driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                time.sleep(1)
        
        # Check if we got enough jobs
        final_job_count = len(driver.find_elements(By.CSS_SELECTOR, ".block-job-list .view_job_item"))
        
        if final_job_count >= MIN_EXPECTED_JOBS:
            # Good - we have enough jobs
            break
        elif reload_attempt < max_reload_attempts - 1:
            # Not enough jobs - reload page
            sys.stdout.write(f"\r[Page {page_num}] ⚠️ Only {final_job_count} jobs, reloading... (Attempt {reload_attempt + 2}/{max_reload_attempts})")
            sys.stdout.flush()
            time.sleep(2)
            continue
        else:
            # Last attempt - use what we have
            logger.warning(f"Page {page_num}: Only {final_job_count} jobs after {max_reload_attempts} attempts")
    
    print("")  # Newline after progress bar
    
    # ==========================================================================
    # PARSING (Sau khi đã đảm bảo load đủ)
    # ==========================================================================
    
    soup = BeautifulSoup(driver.page_source, 'html.parser')
    
    # Get total jobs count (only on first page)
    if page_num == 1:
        total_count = get_total_jobs_count(soup)
    
    # Parse job links
    all_links = soup.find_all('a', href=True)
    job_links = [link for link in all_links if '-jv' in link.get('href', '')]
    
    # Deduplicate and format
    seen_urls = set()
    for link in job_links:
        href = link.get('href', '')
        base_url = href.split('?')[0]
        
        if base_url in seen_urls:
            continue
        seen_urls.add(base_url)
        
        match = re.search(r'-(\d+)-jv', base_url)
        if not match:
            continue
        
        job_id = match.group(1)
        
        if href.startswith('http'):
            full_url = href
        elif href.startswith('/'):
            full_url = f"{BASE_URL}{href}"
        else:
            full_url = f"{BASE_URL}/{href}"
        
        slug = base_url.split('/')[-1].replace('-jv', '')
        slug = re.sub(r'-\d+$', '', slug)
        title = slug.replace('-', ' ').title()
        
        jobs.append({
            'job_id': job_id,
            'title': title,
            'source_url': full_url,
        })
    
    return jobs, total_count
def scrape_job_details(driver, job_url: str, job_id: str, title: str) -> Dict:
    """
    Scrape full job details from a detail page.
    
    This function:
    1. Navigates to the job detail URL
    2. Parses JSON-LD structured data
    3. Parses HTML for additional fields
    4. Returns a complete job dictionary
    """
    # Initialize with default values
    job_data = {
        # Basic info
        "job_id": job_id,
        "job_title": clean_text(re.sub(r'\s*\d+\?.*$', '', title)),
        
        # Company info
        "company_name": "N/A",
        "company_type": "N/A",
        "company_size": "N/A",
        "company_rating": "N/A",
        "company_revenue": "N/A",
        
        # Job details
        "salary": "N/A",
        "location_specific_address": "N/A",
        "city": "N/A",
        "seniority": "N/A",
        "industry": "N/A",
        "skills": "N/A",
        "years_of_experience": "N/A",
        
        # Content sections
        "job_description": "N/A",
        "job_requirements": "N/A",
        "benefits": "N/A",
        "top_3_reasons": "N/A",
        
        # Additional fields
        "education_level": "N/A",
        "contract_type": "N/A",
        "working_days": "N/A",
        "ot_policy": "N/A",
        "date_posted": "N/A",
        
        # VietnamWorks specific
        "expiry_date": "N/A",
        "quantity": "N/A",
        "gender_requirement": "N/A",
        "age_requirement": "N/A",
        "marital_status": "N/A",
        "probation_period": "N/A",
        "cv_language": "N/A",
        "nationality": "N/A",
        # "field" removed - not in required 34 columns
        "keywords": "N/A",
        
        # Metadata
        "source": "VietnamWorks",
        "source_url": job_url,
        "scraped_at": datetime.now().isoformat(),
    }
    
    # Navigate to detail page with retry
    soup = None
    soup_for_sidebar = None  # Separate soup for sidebar parsing (BEFORE expand)
    max_retries = 2
    
    for attempt in range(max_retries + 1):
        try:
            driver.get(job_url)
            time.sleep(1)  # Reduced from 2s - Wait for React rendering
            
            # =====================================================================
            # CRITICAL FIX: Parse sidebar BEFORE expand_hidden_content
            # The expand buttons can destroy/hide the sidebar, so we grab it first
            # =====================================================================
            soup_for_sidebar = BeautifulSoup(driver.page_source, 'html.parser')
            
            # =====================================================================
            # SKIP expand_hidden_content to speed up (JSON-LD has most data)
            # Only expand if really needed
            # =====================================================================
            # try:
            #     expanded_count = expand_hidden_content(driver)
            #     if expanded_count > 0:
            #         time.sleep(0.3)
            # except Exception as expand_error:
            #     logger.debug(f"Content expansion warning for {job_id}: {expand_error}")
            
            # Parse the page (JSON-LD contains most important data)
            soup = BeautifulSoup(driver.page_source, 'html.parser')
            break
        except Exception as e:
            logger.warning(f"Attempt {attempt + 1} failed for job {job_id}: {e}")
            if attempt < max_retries:
                time.sleep(0.5)  # Reduced from 1s
            else:
                logger.error(f"Failed to load job {job_id} after {max_retries + 1} attempts")
                return job_data
    
    if not soup:
        return job_data
    
    # =========================================================================
    # PARSE JSON-LD (Primary source - most reliable)
    # Use soup_for_sidebar (BEFORE expand) to ensure JSON-LD is intact
    # =========================================================================
    json_ld_soup = soup_for_sidebar if soup_for_sidebar else soup
    json_ld_data = parse_json_ld(json_ld_soup)
    
    if json_ld_data:
        if json_ld_data.get('job_title'):
            job_data['job_title'] = json_ld_data['job_title']
        
        if json_ld_data.get('company_name'):
            job_data['company_name'] = json_ld_data['company_name']
        
        if json_ld_data.get('salary'):
            job_data['salary'] = json_ld_data['salary']
        
        if json_ld_data.get('location'):
            job_data['location_specific_address'] = json_ld_data['location']
        
        if json_ld_data.get('city_raw'):
            job_data['city'] = extract_city(json_ld_data['city_raw'])
        
        if json_ld_data.get('industry'):
            job_data['industry'] = json_ld_data['industry']
        
        if json_ld_data.get('skills'):
            job_data['skills'] = json_ld_data['skills']
        
        if json_ld_data.get('date_posted'):
            job_data['date_posted'] = json_ld_data['date_posted']
        
        if json_ld_data.get('expiry_date'):
            job_data['expiry_date'] = json_ld_data['expiry_date']
        
        if json_ld_data.get('contract_type'):
            job_data['contract_type'] = json_ld_data['contract_type']
        
        # Job Description from JSON-LD (HTML content)
        if json_ld_data.get('description_html'):
            desc_html = json_ld_data['description_html']
            desc_soup = BeautifulSoup(desc_html, 'html.parser')
            job_data['job_description'] = clean_text(desc_soup.get_text(separator=' '))
        
        # Parse benefits from JSON-LD HTML
        benefits_html = json_ld_data.get('benefits_html', '')
        if benefits_html:
            benefits_soup = BeautifulSoup(benefits_html, 'html.parser')
            benefits_list = [li.get_text(strip=True) for li in benefits_soup.find_all('li')]
            if benefits_list:
                job_data['benefits'] = ', '.join(benefits_list)
                job_data['top_3_reasons'] = ', '.join(benefits_list[:3])
    
    # =========================================================================
    # PARSE HTML (Secondary source - for additional fields)
    # =========================================================================
    
    # =========================================================================
    # CRITICAL: Use soup_for_sidebar (captured BEFORE expand_hidden_content)
    # for sidebar parsing, because the expand buttons can destroy the sidebar
    # =========================================================================
    sidebar_soup = soup_for_sidebar if soup_for_sidebar else soup
    
    # Job Info sidebar - Primary parser (searches by text content)
    job_info = parse_job_info_section(sidebar_soup)
    
    # DEBUG: Log what sidebar parser found
    if job_info:
        logger.debug(f"Job {job_id} - Sidebar parsed: {list(job_info.keys())}")
    else:
        logger.debug(f"Job {job_id} - Sidebar parsed: NOTHING FOUND")
    
    for field, value in job_info.items():
        if value and job_data.get(field) in ['N/A', '', None]:
            job_data[field] = value

    # Parse sidebar again on expanded page to catch hidden items revealed after clicks
    job_info_expanded = parse_job_info_section(soup)
    for field, value in job_info_expanded.items():
        if value and job_data.get(field) in ['N/A', '', None]:
            job_data[field] = value
    
    # Job Info - Fallback parser (uses regex patterns on full page)
    # This catches values that the primary parser might have missed
    # Use sidebar_soup here too to avoid picking up garbage from expanded content
    job_info_fallback = parse_job_info_fallback(sidebar_soup)
    
    # DEBUG: Log what fallback parser found
    if job_info_fallback:
        logger.debug(f"Job {job_id} - Fallback parsed: {list(job_info_fallback.keys())}")
    
    for field, value in job_info_fallback.items():
        if value and job_data.get(field) in ['N/A', '', None]:
            job_data[field] = value
    
    # Job Description
    if job_data['job_description'] == 'N/A':
        job_desc = parse_content_section(soup, 'Mô tả công việc')
        if job_desc:
            job_data['job_description'] = job_desc
    
    # Job Requirements
    if job_data['job_requirements'] == 'N/A':
        job_req = parse_job_requirements_section(soup)
        if not job_req:
            # fallback: try generic "Yêu cầu" if exists
            job_req = parse_content_section(soup, r'Yêu cầu')
        if not job_req and soup_for_sidebar:
            job_req = parse_job_requirements_section(soup_for_sidebar)
        if job_req:
            job_data['job_requirements'] = job_req
    
    # Benefits (fallback)
    if job_data['benefits'] == 'N/A':
        benefits = parse_benefits_section(soup)
        if benefits:
            job_data['benefits'] = benefits
            job_data['top_3_reasons'] = ', '.join(benefits.split(', ')[:3])
    
    # Keywords / Tags
    if job_data['keywords'] == 'N/A':
        kw = parse_keywords(soup)
        if kw:
            job_data['keywords'] = kw
    
    # Work Location
    if job_data['location_specific_address'] == 'N/A':
        location = parse_location_section(soup)
        if location:
            job_data['location_specific_address'] = location
    
    # City extraction
    if job_data['city'] == 'N/A' and job_data['location_specific_address'] != 'N/A':
        job_data['city'] = extract_city(job_data['location_specific_address'])
    
    # Company Size
    if job_data['company_size'] == 'N/A':
        company_size = parse_company_size(soup)
        if company_size and company_size != 'N/A':
            job_data['company_size'] = company_size
    
    # Expiry Date
    if job_data['expiry_date'] == 'N/A':
        expiry = parse_expiry_date(soup)
        if expiry:
            job_data['expiry_date'] = expiry
    
    return job_data


def save_data(all_jobs: List[Dict], output_dir: Path, filename_base: str) -> bool:
    """
    Save jobs data to CSV and Excel files.
    Called IMMEDIATELY after each page is scraped.
    
    Args:
        all_jobs: List of all job dictionaries scraped so far
        output_dir: Output directory
        filename_base: Base filename (without extension)
    
    Returns:
        True if save successful, False otherwise
    """
    if not all_jobs:
        return False
    
    df = pd.DataFrame(all_jobs)
    
    csv_path = output_dir / f"{filename_base}.csv"
    excel_path = output_dir / f"{filename_base}.xlsx"
    
    try:
        df.to_csv(csv_path, index=False, encoding='utf-8-sig')
        df.to_excel(excel_path, index=False, engine='openpyxl')
        return True
    except Exception as e:
        logger.error(f"Failed to save files: {e}")
        return False


def scrape_vietnamworks(
    output_dir: Path,
    max_pages: Optional[int] = None,
    category: str = DEFAULT_CATEGORY,
    headless: bool = True,
    restart_every_n_pages: int = 10  # Restart browser every N pages (increased from 5)
) -> pd.DataFrame:
    """
    Main scraping function for VietnamWorks.
    
    Implements:
    - PAGE-BY-PAGE INCREMENTAL SAVING: Data saved after EACH page
    - BROWSER RESTART: Restart browser every N pages to free RAM & avoid blocking
    - SMART RETRY: Handle network errors gracefully
    
    Args:
        output_dir: Directory to save output files
        max_pages: Maximum pages to scrape (None = scrape all)
        category: Job category ID (5 = IT Software)
        headless: Run browser in headless mode
        restart_every_n_pages: Restart browser every N pages (default: 5)
    
    Returns:
        DataFrame with all scraped jobs
    """
    # =========================================================================
    # STEP 1: Initialize
    # =========================================================================
    all_jobs_data: List[Dict] = []
    seen_job_ids: set = set()  # For deduplication
    start_time = datetime.now()
    today = date.today()
    filename_base = f"vietnamworks_jobs_{today.isoformat()}"
    
    print(f"\n{'=' * 70}")
    print(f"🚀 VIETNAMWORKS SCRAPER - IT JOBS")
    print(f"{'=' * 70}")
    print(f"📅 Date: {today.strftime('%d/%m/%Y')}")
    print(f"📁 Output: {output_dir}")
    print(f"💾 Files: {filename_base}.csv / .xlsx")
    print(f"🔄 Browser restart: every {restart_every_n_pages} pages")
    print(f"{'=' * 70}\n")
    
    # =========================================================================
    # HELPER: Start/Restart browser
    # =========================================================================
    def start_browser():
        print("🔧 Starting browser...")
        return setup_driver(headless=headless)
    
    def restart_browser(old_driver):
        """Safely close old browser and start a new one."""
        print("\n🔄 Restarting browser to free memory...")
        try:
            old_driver.quit()
        except Exception:
            pass
        time.sleep(1.5)  # Reduced from 3s
        return start_browser()
    
    # Initialize driver
    driver = start_browser()
    pages_since_restart = 0
    
    try:
        # =====================================================================
        # STEP 2: Get total job count from first page
        # =====================================================================
        print("📊 Fetching job count from first page...")
        job_urls_page1, total_jobs = scrape_listing_page(driver, 1, category)
        pages_since_restart += 1
        
        if total_jobs > 0:
            estimated_pages = (total_jobs // JOBS_PER_PAGE) + 1
            print(f"   Found {total_jobs} jobs (~{estimated_pages} pages)")
        else:
            estimated_pages = 50  # Default fallback
            print(f"   Could not detect total count, estimating {estimated_pages} pages")
        
        if max_pages:
            estimated_pages = min(estimated_pages, max_pages)
            print(f"   ⚠️  Limited to {max_pages} pages by user")
        
        print(f"{'=' * 70}\n")
        
        # =====================================================================
        # STEP 3: Page-by-page scraping loop
        # =====================================================================
        page = 1
        consecutive_empty = 0
        
        while page <= estimated_pages + 5:  # Allow some buffer
            # =================================================================
            # STEP 3x: BROWSER RESTART CHECK (every N pages)
            # =================================================================
            if pages_since_restart >= restart_every_n_pages and page > 1:
                driver = restart_browser(driver)
                pages_since_restart = 0
                time.sleep(2)  # Extra wait after restart
            
            print(f"[Page {page}/{estimated_pages}] ", end="", flush=True)
            
            # -----------------------------------------------------------------
            # STEP 3a: Scrape listing page to get job URLs
            # -----------------------------------------------------------------
            if page == 1:
                # Already scraped page 1 for job count
                job_urls = job_urls_page1
            else:
                _random_delay(0.5, 1.0)  # Fast delay between pages
                
                # Try scraping with retry on failure
                try:
                    job_urls, _ = scrape_listing_page(driver, page, category)
                except Exception as e:
                    logger.warning(f"Page {page} failed: {e}, restarting browser...")
                    driver = restart_browser(driver)
                    pages_since_restart = 0
                    time.sleep(2)
                    try:
                        job_urls, _ = scrape_listing_page(driver, page, category)
                    except Exception as e2:
                        logger.error(f"Page {page} failed again: {e2}")
                        job_urls = []
            
            pages_since_restart += 1
            
            if not job_urls:
                consecutive_empty += 1
                print(f"⚠️  No jobs found")
                
                if consecutive_empty >= 3:  # Increased from 2
                    print(f"\n✅ Stopping: {consecutive_empty} consecutive empty pages")
                    break
                
                page += 1
                continue
            else:
                consecutive_empty = 0
            
            print(f"⏳ {len(job_urls)} jobs... ", end="", flush=True)
            
            # -----------------------------------------------------------------
            # STEP 3b: Scrape details for each job URL
            # -----------------------------------------------------------------
            page_jobs = []
            failed_jobs = 0
            
            for i, job_info in enumerate(job_urls, 1):
                job_id = job_info['job_id']
                
                # Skip if already scraped (deduplication)
                if job_id in seen_job_ids:
                    continue
                
                try:
                    _random_delay(0.2, 0.4)  # Fast delay between job details
                    
                    # Navigate to detail page and extract data
                    full_job = scrape_job_details(
                        driver,
                        job_info['source_url'],
                        job_info['job_id'],
                        job_info['title']
                    )
                    
                    if full_job:
                        page_jobs.append(full_job)
                        seen_job_ids.add(job_id)
                    
                    # Progress indicator
                    if i % 10 == 0:
                        print(f"{i}/{len(job_urls)}... ", end="", flush=True)
                        
                except Exception as e:
                    logger.error(f"Failed to scrape job {job_id}: {e}")
                    failed_jobs += 1
                    
                    # If too many consecutive failures, restart browser
                    if failed_jobs >= 5:
                        logger.warning("Too many failures, restarting browser...")
                        driver = restart_browser(driver)
                        pages_since_restart = 0
                        failed_jobs = 0
                        time.sleep(2)
                    continue
            
            # -----------------------------------------------------------------
            # STEP 3c: Add to master list
            # -----------------------------------------------------------------
            all_jobs_data.extend(page_jobs)
            
            # -----------------------------------------------------------------
            # STEP 3d: CRITICAL - SAVE IMMEDIATELY AFTER EACH PAGE
            # -----------------------------------------------------------------
            if page_jobs:
                save_success = save_data(all_jobs_data, output_dir, filename_base)
                save_status = "💾" if save_success else "⚠️"
            else:
                save_status = "⏭️"
            
            print(f"✅ +{len(page_jobs)} jobs (Total: {len(all_jobs_data)}) {save_status}")
            
            # -----------------------------------------------------------------
            # STEP 3e: Progress report every 5 pages
            # -----------------------------------------------------------------
            if page % 5 == 0:
                elapsed = (datetime.now() - start_time).total_seconds()
                avg_time = elapsed / page
                remaining = estimated_pages - page
                eta_minutes = int((remaining * avg_time) / 60)
                
                print(f"\n⏱️  Progress: {page}/{estimated_pages} pages | "
                      f"Total: {len(all_jobs_data)} jobs | "
                      f"ETA: {eta_minutes}m\n")
            
            # -----------------------------------------------------------------
            # STEP 3f: Check stop conditions
            # -----------------------------------------------------------------
            if max_pages and page >= max_pages:
                print(f"\n✅ Reached max pages limit ({max_pages})")
                break
            
            page += 1
    
    finally:
        # =====================================================================
        # STEP 4: Cleanup
        # =====================================================================
        print("\n🔧 Closing browser...")
        try:
            driver.quit()
        except Exception:
            pass
    
    # =========================================================================
    # STEP 5: Final report
    # =========================================================================
    elapsed_total = (datetime.now() - start_time).total_seconds()
    
    print(f"\n{'=' * 70}")
    print(f"✅ SCRAPING COMPLETED!")
    print(f"{'=' * 70}")
    print(f"📊 Total jobs scraped: {len(all_jobs_data)}")
    print(f"📄 Pages scraped: {page}")
    print(f"⏱️  Total time: {int(elapsed_total // 60)}m {int(elapsed_total % 60)}s")
    print(f"📈 Average: {len(all_jobs_data) / max(page, 1):.1f} jobs/page")
    print(f"{'=' * 70}\n")
    
    return pd.DataFrame(all_jobs_data)


# ==============================================================================
# MAIN ENTRY POINT
# ==============================================================================

if __name__ == "__main__":
    # Đổi thành DEBUG để xem chi tiết parsing
    # level=logging.DEBUG sẽ hiện tất cả thông tin debug
    # level=logging.INFO chỉ hiện thông tin quan trọng
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s - %(message)s"
    )
    
    # ===========================================================================
    # QUICK TEST: Kiểm tra parse_job_info_section với file HTML local
    # Uncomment đoạn code dưới để test parsing trước khi chạy scraper
    # ===========================================================================
    # import sys
    # test_html_file = "Tuyển Database Administration Officer_H.O (Chuyên Viên Quản Lý Cơ Sở Dữ Liệu_Hội Sở) tại Ngân Hàng TNHH Indovina – Hội Sở T12_2025.html"
    # try:
    #     with open(test_html_file, 'r', encoding='utf-8') as f:
    #         test_soup = BeautifulSoup(f.read(), 'html.parser')
    #     result = parse_job_info_section(test_soup)
    #     print("TEST PARSE RESULT:")
    #     for k, v in result.items():
    #         print(f"  {k}: {v}")
    #     sys.exit(0)
    # except FileNotFoundError:
    #     print(f"Test file not found: {test_html_file}")
    # ===========================================================================
    
    try:
        # Create output folder
        today = date.today()
        folder_name = today.strftime("%d%m%Y")
        output_dir = Path(f"data/raw/Job_Data/{folder_name}")
        output_dir.mkdir(parents=True, exist_ok=True)
        
        print(f"\n{'=' * 70}")
        print(f"🚀 VIETNAMWORKS SCRAPER")
        print(f"📅 {today.strftime('%d/%m/%Y')}")
        print(f"{'=' * 70}")
        
        # =================================================================
        # SCRAPE ALL IT JOBS
        # =================================================================
        df = scrape_vietnamworks(
            output_dir=output_dir,
            max_pages=None,  # Scrape all pages
            category="5",    # IT Software
            headless=True
        )
        
        if df.empty:
            print("❌ No jobs scraped!")
            sys.exit(1)
        
        # =================================================================
        # DEDUPLICATE
        # =================================================================
        print(f"\n{'=' * 70}")
        print("🔍 DEDUPLICATION CHECK")
        print(f"{'=' * 70}")
        print(f"📊 Total jobs: {len(df)}")
        
        if 'job_id' in df.columns:
            unique_ids = df['job_id'].nunique()
            duplicates = len(df) - unique_ids
            
            print(f"✅ Unique job IDs: {unique_ids}")
            print(f"❌ Duplicates: {duplicates} ({duplicates / len(df) * 100:.1f}%)")
            
            if duplicates > 0:
                print("\n🔧 Removing duplicates...")
                df = df.drop_duplicates(subset='job_id', keep='first')
                print(f"✅ After deduplication: {len(df)} jobs")
        
        # =================================================================
        # FINAL SAVE
        # =================================================================
        output_csv = output_dir / f"vietnamworks_jobs_{today.isoformat()}.csv"
        output_excel = output_dir / f"vietnamworks_jobs_{today.isoformat()}.xlsx"
        
        df.to_csv(output_csv, index=False, encoding='utf-8-sig')
        df.to_excel(output_excel, index=False, engine='openpyxl')
        
        print(f"\n{'=' * 70}")
        print("✅ FINAL OUTPUT")
        print(f"{'=' * 70}")
        print(f"📊 Total jobs: {len(df)}")
        print(f"💾 CSV: {output_csv.name}")
        print(f"💾 Excel: {output_excel.name}")
        print(f"📦 Size: {output_csv.stat().st_size / 1024:.1f} KB")
        
        # Show columns
        print(f"\n📋 Columns ({len(df.columns)}):")
        print("-" * 70)
        for i, col in enumerate(df.columns, 1):
            print(f"  {i:2d}. {col}")
        
        # Show sample
        print(f"\n📋 Sample (first 5 jobs):")
        print("-" * 70)
        for idx, (_, row) in enumerate(df.head(5).iterrows(), start=1):
            title = str(row.get('job_title', ''))[:40]
            company = str(row.get('company_name', ''))[:25]
            city = str(row.get('city', ''))
            print(f"{idx}. {title:40s} | {company:25s} | {city}")
        
        print(f"\n{'=' * 70}")
        print("🎉 DONE!")
        print(f"{'=' * 70}\n")
        
    except KeyboardInterrupt:
        print("\n\n⚠️  Scraping interrupted by user")
        print("💾 Data saved up to the last completed page")
        sys.exit(0)
        
    except Exception as e:
        print(f"\n❌ Scraping failed: {e}")
        logger.exception("Full error:")
        sys.exit(1)
