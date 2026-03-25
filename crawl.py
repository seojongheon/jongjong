import time
import random
import logging
import re
import urllib.parse
from datetime import datetime

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException, NoSuchWindowException

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def random_sleep(min_sec=1, max_sec=3):
    """Sleep for a random amount of time to mimic human behavior."""
    time.sleep(random.uniform(min_sec, max_sec))

def setup_driver():
    options = Options()
    
    # Open Chrome in incognito mode
    options.add_argument("--incognito")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)
    
    driver = webdriver.Chrome(options=options)
    
    # Stealth mechanism
    driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
        "source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
    })
    
    return driver

def scrape_naver_blogs():
    # 1. Ask user for a keyword input
    keyword = input("Enter a keyword to search on Naver: ")
    
    logger.info("Initializing Chrome Driver in Incognito mode...")
    driver = setup_driver()
    wait = WebDriverWait(driver, 10)
    
    results = []
    
    try:
        # Navigate to Naver search page
        logger.info("Navigating to www.naver.com...")
        driver.get("https://www.naver.com/")
        random_sleep(1.5, 3.0)
        
        # Search the keyword
        logger.info(f"Searching for '{keyword}'...")
        try:
            search_box = wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "#query")))
            search_box.send_keys(keyword)
            search_box.send_keys(Keys.RETURN)
        except TimeoutException:
            # Fallback if search box fails
            encoded_keyword_fw = urllib.parse.quote_plus(keyword)
            driver.get(f"https://search.naver.com/search.naver?query={encoded_keyword_fw}")
        
        random_sleep(2.0, 4.0)
        
        # ---------------------------------------------------------
        # FIX 1: Navigate to NEW blog search results using ssc
        # ---------------------------------------------------------
        logger.info("Navigating to NEW blog search results (ssc=tab.blog.all)...")
        
        encoded_keyword = keyword.replace(" ", "+") # or urllib.parse.quote_plus(keyword) string safety
        encoded_keyword = urllib.parse.quote_plus(keyword)
        driver.get(f"https://search.naver.com/search.naver?ssc=tab.blog.all&sm=tab_jum&query={encoded_keyword}")
        
        random_sleep(2, 4)
        
        # Validation: ensure we are in the correct tab
        current_url = driver.current_url
        if "ssc=tab.blog.all" not in current_url:
            logger.warning("Not in blog search page. Retrying navigation...")
            driver.get(f"https://search.naver.com/search.naver?ssc=tab.blog.all&sm=tab_jum&query={encoded_keyword}")
            random_sleep(2, 4)
            
            
        # ---------------------------------------------------------
        # FIX 2: Collect URLs using the updated structure
        # ---------------------------------------------------------
        logger.info("Collecting up to 20 blog URLs from NEW structure...")
        
        blog_urls = []
        consecutive_scrolls = 0
        
        while len(blog_urls) < 20 and consecutive_scrolls < 5:
            
            # NEW STRUCTURE: anchor tags inside result blocks
            elements = driver.find_elements(By.XPATH, "//a[contains(@href,'blog.naver.com')]")
            
            initial_count = len(blog_urls)
            
            for el in elements:
                try:
                    href = el.get_attribute("href")
                    
                    if href and "blog.naver.com" in href:
                        
                        # Normalize mobile links to prevent missing iFrame detection later
                        clean_href = href.replace("m.blog.naver.com", "blog.naver.com")
                        
                        # Clean URL pattern only (real posts)
                        if "/PostView.naver" in clean_href or re.search(r'blog\.naver\.com/[^/]+/\d+', clean_href):
                            
                            if clean_href not in blog_urls:
                                blog_urls.append(clean_href)
                                
                                if len(blog_urls) >= 20:
                                    break
                                    
                except Exception:
                    continue
            
            if len(blog_urls) == initial_count:
                consecutive_scrolls += 1
            else:
                consecutive_scrolls = 0
            
            if len(blog_urls) < 20:
                driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                random_sleep(2, 4)
        
        blog_urls = blog_urls[:20]
        
        logger.info(f"Collected total {len(blog_urls)} URLs.")
        if len(blog_urls) > 0:
            logger.info(f"Sample URLs: {blog_urls[:3]}")
            
        if len(blog_urls) == 0:
            logger.error("No blog URLs collected. Valid selectors failed.")
            
            
        # Visit each blog URL
        for idx, url in enumerate(blog_urls, 1):
            logger.info(f"Visiting Blog {idx}/{len(blog_urls)}: {url}")
            try:
                driver.get(url)
            except NoSuchWindowException:
                logger.error("Browser window closed unexpectedly. Halting crawl.")
                break
                
            random_sleep(1.5, 3.5)
            
            title = "Unknown Title"
            content = ""
            
            try:
                # Handle iframe context (mainFrame)
                try:
                    iframe = wait.until(EC.presence_of_element_located((By.ID, "mainFrame")))
                    driver.switch_to.frame(iframe)
                except TimeoutException:
                    logger.debug("No iframe found natively, scanning main document.")
                
                # Fetch specific content container
                container = wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, ".se-main-container, #postViewArea")))
                
                # Capture Title
                try:
                    title_el = driver.find_element(By.CSS_SELECTOR, ".se-title-text, .pcol1, h3")
                    title = title_el.text.strip()
                except NoSuchElementException:
                    pass
                
                # Capture Content safely
                paragraphs = container.find_elements(By.CSS_SELECTOR, "p.se-text-paragraph, span.se-fs15, .se-module-text")
                texts = [p.text.strip() for p in paragraphs if p.text.strip()]
                
                if not texts:
                    content = container.text.strip()
                else:
                    seen = set()
                    unique_texts = []
                    for t in texts:
                        if t not in seen:
                            seen.add(t)
                            unique_texts.append(t)
                    content = "\n".join(unique_texts)
                    
            except NoSuchWindowException:
                logger.error("Browser window closed unexpectedly during extraction.")
                break
            except Exception as e:
                logger.error(f"Error extracting data from {url}: {e}")
                
            finally:
                # Safely return to default frame
                try:
                    driver.switch_to.default_content()
                except NoSuchWindowException:
                    break
                except Exception:
                    pass
                
            results.append({
                "title": title,
                "content": content
            })
            
    finally:
        try:
            driver.quit()
        except:
            pass
        logger.info("Browser closed.")
        
    # Generate date
    today = datetime.now().strftime("%Y-%m-%d")

    # Sanitize keyword
    safe_keyword = keyword.strip().replace(" ", "_")

    # Remove special characters (keep Korean/English/numbers/_)
    safe_keyword = re.sub(r'[^가-힣a-zA-Z0-9_]', '', safe_keyword)

    # Count posts
    post_count = len(results)

    # Final filename
    filename = f"{safe_keyword}_{today}_{post_count}posts.txt"

    logger.info(f"Saving results to {filename}...")
    try:
        with open(filename, "w", encoding="utf-8") as f:
            for item in results:
                f.write(f"[{item['title']}]\n")
                f.write(f"{item['content']}\n\n")
                f.write("-----------------------------------\n\n")
        logger.info(f"Successfully saved data to {filename}")
    except Exception as e:
        logger.error(f"Failed to write to file: {e}")

if __name__ == "__main__":
    scrape_naver_blogs()
