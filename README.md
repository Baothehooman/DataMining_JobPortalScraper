# DataMining_JobPortalScraper

Hệ thống thu thập dữ liệu việc làm IT từ các job portal hàng đầu tại Việt Nam: **ITviec**, **VietnamWorks**, và **TopCV**.

## 📋 Mục lục

- [Tổng quan](#tổng-quan)
- [Tính năng](#tính-năng)
- [Yêu cầu hệ thống](#yêu-cầu-hệ-thống)
- [Cài đặt](#cài-đặt)
- [Cấu hình](#cấu-hình)
- [Hướng dẫn sử dụng](#hướng-dẫn-sử-dụng)
- [Cấu trúc dự án](#cấu-trúc-dự-án)
- [Định dạng dữ liệu đầu ra](#định-dạng-dữ-liệu-đầu-ra)
- [Xử lý lỗi](#xử-lý-lỗi)
- [Lưu ý quan trọng](#lưu-ý-quan-trọng)

## 🎯 Tổng quan

Dự án này được phát triển để thu thập dữ liệu việc làm IT một cách tự động từ 3 trang web tuyển dụng phổ biến nhất tại Việt Nam. Dữ liệu được xuất ra dưới dạng CSV và Excel với schema thống nhất, phục vụ cho các mục đích phân tích và nghiên cứu.

### Các nguồn dữ liệu

- **ITviec** (`https://itviec.com/it-jobs`): Trang tuyển dụng IT chuyên nghiệp
- **VietnamWorks** (`https://www.vietnamworks.com`): Trang tuyển dụng đa ngành, lọc theo category IT
- **TopCV** (`https://www.topcv.vn`): Trang tuyển dụng với nhiều thông tin chi tiết

## ✨ Tính năng

- ✅ **Thu thập tự động**: Scrape toàn bộ danh sách việc làm từ các trang web
- ✅ **Dữ liệu chi tiết**: 34 trường thông tin chuẩn hóa cho mỗi job
- ✅ **Chống phát hiện**: Sử dụng `undetected-chromedriver` để bypass Cloudflare và bot detection
- ✅ **Lưu trữ tăng dần**: Dữ liệu được lưu sau mỗi trang để tránh mất dữ liệu
- ✅ **Xử lý lỗi mạnh mẽ**: Retry tự động, xử lý timeout, stale elements
- ✅ **Định dạng đa dạng**: Xuất ra cả CSV và Excel
- ✅ **Deduplication**: Tự động loại bỏ các job trùng lặp

## 💻 Yêu cầu hệ thống

### Phần mềm cần thiết

- **Python**: 3.10 trở lên (khuyến nghị 3.11+)
- **Google Chrome** hoặc **Chromium**: Phiên bản tương thích với Selenium
- **pip**: Package manager cho Python

### Hệ điều hành

- ✅ macOS
- ✅ Linux
- ✅ Windows

## 📦 Cài đặt

### Bước 1: Clone hoặc tải dự án

```bash
cd "/path/to/your/projects"
# Nếu có Git repository
git clone <repository-url>
cd DataMining_JobPortalScraper
```

### Bước 2: Tạo Virtual Environment (Khuyến nghị)

**macOS / Linux:**
```bash
python3 -m venv venv
source venv/bin/activate
```

**Windows:**
```bash
python -m venv venv
venv\Scripts\activate
```

### Bước 3: Cài đặt dependencies

```bash
# Nâng cấp pip
pip install --upgrade pip

# Cài đặt các package cần thiết
pip install -r requirements.txt
```

### Bước 4: Kiểm tra cài đặt

```bash
python --version  # Nên hiển thị Python 3.10+
pip list  # Kiểm tra các package đã cài
```

## ⚙️ Cấu hình

### Cấu hình ITviec (Tùy chọn)

ITviec có thể yêu cầu đăng nhập để truy cập một số nội dung. Script hỗ trợ sử dụng cookies đã lưu:

1. Chạy script lần đầu, đăng nhập thủ công khi được yêu cầu
2. Cookies sẽ được lưu tự động vào `config/itviec_cookies_uc.pkl`
3. Các lần chạy sau sẽ tự động sử dụng cookies đã lưu

**Lưu ý**: File cookies chứa thông tin nhạy cảm, không nên commit vào Git.

### Cấu hình Chrome Driver

Script sử dụng `undetected-chromedriver` sẽ tự động tải và quản lý ChromeDriver phù hợp với phiên bản Chrome của bạn. Nếu gặp lỗi:

1. Kiểm tra phiên bản Chrome: `chrome://version/`
2. Đảm bảo Chrome đã được cập nhật lên phiên bản mới nhất
3. Nếu vẫn lỗi, có thể chỉnh tham số `version_main` trong code

## 🚀 Hướng dẫn sử dụng

### Chạy Scraper cho ITviec

```bash
cd scrapers
python scrape_itviec.py
```

**Thông tin:**
- Dữ liệu được lưu vào: `data/raw/Job_Data/Itviec/`
- File output: `itviec_YYYY-MM-DD.csv` và `itviec_YYYY-MM-DD.xlsx`
- Log được ghi vào console (có thể redirect vào file)

**Thời gian ước tính**: 2-4 giờ tùy số lượng job (thường 1000-2000 jobs)

### Chạy Scraper cho VietnamWorks

```bash
cd scrapers
python scrape_vietnamworks.py
```

**Thông tin:**
- Dữ liệu được lưu vào: `data/raw/Job_Data/Vietnamworks/`
- File output: `vietnamworks_jobs_YYYY-MM-DD.csv` và `vietnamworks_jobs_YYYY-MM-DD.xlsx`
- Scrape theo category IT (g=5)

**Thời gian ước tính**: 1-3 giờ

### Chạy Scraper cho TopCV

```bash
cd scrapers
python topcv_scraper_full.py
```

**Thông tin:**
- Dữ liệu được lưu vào: `data/raw/Job_Data/Topcv/`
- File output: `topcv_jobs_YYYY-MM-DD.csv` và `topcv_jobs_YYYY-MM-DD.xlsx`
- Có thể tạo các file part nếu scrape nhiều trang

**Thời gian ước tính**: 3-5 giờ (do cần scrape chi tiết từng job)

### Chạy tất cả scrapers (Tuần tự)

```bash
cd scrapers

# Chạy từng scraper một
python scrape_itviec.py
python scrape_vietnamworks.py
python topcv_scraper_full.py
```

**Lưu ý**: Mỗi scraper có thể mất vài giờ để hoàn thành. Khuyến nghị chạy vào buổi tối hoặc khi không cần sử dụng máy tính.

## 📁 Cấu trúc dự án

```
DataMining_JobPortalScraper/
│
├── scrapers/                    # Thư mục chứa các script scraper
│   ├── scrape_itviec.py        # Scraper cho ITviec
│   ├── scrape_vietnamworks.py  # Scraper cho VietnamWorks
│   └── topcv_scraper_full.py   # Scraper cho TopCV
│
├── data/                        # Thư mục chứa dữ liệu
│   └── raw/
│       └── Job_Data/           # Dữ liệu thô đã scrape
│           ├── Itviec/         # Dữ liệu từ ITviec
│           ├── Vietnamworks/   # Dữ liệu từ VietnamWorks
│           └── Topcv/          # Dữ liệu từ TopCV
│
├── html_samples/                # Các file HTML mẫu để tham khảo
│   ├── Itviec/                 # Mẫu HTML từ ITviec
│   │   ├── Itviec1_listing_page.html
│   │   └── Itviec1_listing_page_files/
│   ├── Vietnamworks/           # Mẫu HTML từ VietnamWorks
│   │   ├── Vietnamworks1_listing_page.html
│   │   ├── Vietnamworks2_job_detail.html
│   │   └── ...
│   ├── Topcv/                  # Mẫu HTML từ TopCV
│   │   ├── Topcv1_listing_page.html
│   │   ├── Topcv2_company_page.html
│   │   ├── Topcv3_job_detail.html
│   │   └── ...
│   └── tests/                  # Các file test/debug
│
├── config/                      # Thư mục cấu hình
│   └── itviec_cookies_uc.pkl   # Cookies cho ITviec (không commit)
│
├── venv/                        # Virtual environment (không commit)
│
├── requirements.txt             # Danh sách dependencies
├── .gitignore                   # Git ignore rules
└── README.md                    # File này
```

## 📊 Định dạng dữ liệu đầu ra

Mỗi scraper xuất ra dữ liệu với **34 cột** thống nhất:

### Các trường thông tin chính:

1. **Thông tin cơ bản**:
   - `job_title`: Tên vị trí công việc
   - `company_name`: Tên công ty
   - `job_url`: Link đến trang chi tiết job
   - `company_url`: Link đến trang công ty

2. **Địa điểm & Lương**:
   - `location`: Địa điểm làm việc
   - `city`: Thành phố (đã chuẩn hóa)
   - `salary_min`, `salary_max`: Mức lương (VND)
   - `salary_range`: Mô tả lương dạng text

3. **Yêu cầu**:
   - `skills`: Danh sách kỹ năng (comma-separated)
   - `experience_level`: Cấp độ kinh nghiệm
   - `seniority`: Cấp bậc (Junior, Middle, Senior, etc.)
   - `education`: Yêu cầu học vấn

4. **Mô tả**:
   - `job_description`: Mô tả công việc
   - `requirements`: Yêu cầu ứng viên
   - `benefits`: Quyền lợi

5. **Metadata**:
   - `date_posted`: Ngày đăng
   - `date_scraped`: Ngày scrape
   - `source`: Nguồn (ITviec/VietnamWorks/TopCV)

**Xem file CSV/Excel để biết đầy đủ 34 cột.**

## ⚠️ Xử lý lỗi

### Lỗi thường gặp

1. **ChromeDriver version mismatch**
   ```
   Solution: Cập nhật Chrome lên phiên bản mới nhất
   ```

2. **Timeout errors**
   ```
   Solution: Script tự động retry. Nếu vẫn lỗi, kiểm tra kết nối internet
   ```

3. **Cloudflare/Bot detection**
   ```
   Solution: Script sử dụng undetected-chromedriver. Nếu vẫn bị chặn, 
   thử chạy lại sau vài phút hoặc thay đổi user agent
   ```

4. **Memory issues (với dataset lớn)**
   ```
   Solution: Script tự động lưu sau mỗi trang. Nếu vẫn lỗi, 
   tăng thời gian delay giữa các request
   ```

### Debug mode

Để xem log chi tiết, có thể chỉnh level logging trong code:

```python
logging.basicConfig(level=logging.DEBUG)  # Thay vì INFO
```

## 🔒 Lưu ý quan trọng

### Đạo đức và Pháp lý

- ✅ **Tuân thủ robots.txt**: Kiểm tra và tuân thủ file robots.txt của các trang web
- ✅ **Rate limiting**: Script đã có delay giữa các request để tránh overload server
- ✅ **Mục đích nghiên cứu**: Dữ liệu chỉ nên dùng cho mục đích nghiên cứu và học tập
- ⚠️ **Không chia sẻ dữ liệu**: Không chia sẻ dữ liệu scrape được công khai

### Bảo mật

- 🔐 **Cookies**: File `config/*.pkl` chứa thông tin đăng nhập, **KHÔNG commit vào Git**
- 🔐 **Personal data**: Dữ liệu scrape có thể chứa thông tin cá nhân, xử lý cẩn thận

### Hiệu suất

- ⏱️ **Thời gian chạy**: Mỗi scraper có thể mất vài giờ
- 💾 **Dung lượng**: Mỗi file CSV có thể từ vài MB đến vài chục MB
- 🖥️ **Tài nguyên**: Scraper sử dụng Chrome, cần RAM và CPU đủ

### Bảo trì

- 🔄 **Cập nhật định kỳ**: Các trang web có thể thay đổi cấu trúc HTML, cần cập nhật selector
- 📝 **Log files**: Kiểm tra log để phát hiện lỗi sớm
- 🧹 **Dọn dẹp**: Xóa các file data cũ nếu không cần thiết

## 📝 Ghi chú

- Dự án này được phát triển cho mục đích học tập và nghiên cứu
- Các selector và logic có thể cần điều chỉnh khi các trang web thay đổi
- Khuyến nghị chạy scrapers vào buổi tối hoặc khi không sử dụng máy tính

## 👨‍💻 Tác giả

Dự án được phát triển cho môn học Data Mining - Semester 4.1

## 📄 License

Dự án này chỉ dùng cho mục đích học tập và nghiên cứu.

---

**Chúc bạn scrape dữ liệu thành công! 🚀**
