"""
eBay Headphones Web Scraper

This script scrapes headphone listings from eBay across multiple categories and brands,
extracts comprehensive product data (40+ fields), and stores it in a CSV file.

Features:
- Scrapes 20+ eBay category/brand pages with pagination
- Extracts detailed product information from each listing
- Handles duplicates by updating incomplete records
- Implements ethical scraping with rate limiting
- Supports test mode for quick validation

Usage:
    python 01_web_scraping.py              # Full scrape
    python 01_web_scraping.py --test       # Test mode (first page, max 10 products)
    
Author: Generated for eBay Headphones Market Analysis
Date: 2026-01-17
"""

import time
import random
import sys
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock
from queue import Queue
import threading

import pandas as pd
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from bs4 import BeautifulSoup

# ============================================================================
# CONFIGURATION
# ============================================================================

# Test mode flag (can be overridden by command line argument)
TEST_MODE = '--test' in sys.argv

# URL Configuration with page ranges
CATEGORY_URLS = {
    'all_headphones': {'url': 'https://www.ebay.com/b/Headphones/112529/bn_879608', 'pages': 170},
    'unbranded': {'url': 'https://www.ebay.com/b/Unbranded-Headphones/112529/bn_881428', 'pages': 170},
    'bose': {'url': 'https://www.ebay.com/b/Bose-Headphones/112529/bn_881232', 'pages': 143},
    'beats': {'url': 'https://www.ebay.com/b/Beats-by-Dre-Headphones/112529/bn_880687', 'pages': 170},
    'sony': {'url': 'https://www.ebay.com/b/Sony-Headphones/112529/bn_882209', 'pages': 170},
    'jbl': {'url': 'https://www.ebay.com/b/JBL-Headphones/112529/bn_883513', 'pages': 143},
    'skullcandy': {'url': 'https://www.ebay.com/b/Skullcandy-Headphones/112529/bn_885811', 'pages': 74},
    'sennheiser': {'url': 'https://www.ebay.com/b/Sennheiser-Headphones/112529/bn_885193', 'pages': 72},
    'apple': {'url': 'https://www.ebay.com/b/Apple-Headphones/112529/bn_886136', 'pages': 96},
    'inear': {'url': 'https://www.ebay.com/b/InEar-Headphones/112529/bn_7115658677', 'pages': 97},
    'audio_technica': {'url': 'https://www.ebay.com/b/Audio-Technica-Headphones/112529/bn_884021', 'pages': 56},
    'jabra': {'url': 'https://www.ebay.com/b/Jabra-Headphones/112529/bn_884336', 'pages': 40},
    'beyerdynamic': {'url': 'https://www.ebay.com/b/beyerdynamic-Headphones/112529/bn_884950', 'pages': 11},
    'philips': {'url': 'https://www.ebay.com/b/Philips-Headphones/112529/bn_56024125', 'pages': 23},
    'samsung': {'url': 'https://www.ebay.com/b/Samsung-Headphones/112529/bn_880667', 'pages': 21},
    'anker': {'url': 'https://www.ebay.com/b/Anker-Headphones/112529/bn_88425632', 'pages': 20},
    'shure': {'url': 'https://www.ebay.com/b/Shure-Headphones/112529/bn_886433', 'pages': 16},
    'akg': {'url': 'https://www.ebay.com/b/AKG-Headphones/112529/bn_885818', 'pages': 17},
    'jlab': {'url': 'https://www.ebay.com/b/JLab-Headphones/112529/bn_883922', 'pages': 64},
    'aftershokz': {'url': 'https://www.ebay.com/b/AfterShokz-Headphones/112529/bn_25117360', 'pages': 14},
    'bang_olufsen': {'url': 'https://www.ebay.com/b/Bang-Olufsen-Headphones/112529/bn_56023971', 'pages': 8},
    'best_offer': {'url': 'https://www.ebay.com/b/Headphones/112529/bn_879608?LH_BO=1', 'pages': 170},
    'auction': {'url': 'https://www.ebay.com/b/Headphones/112529/bn_879608?LH_Auction=1', 'pages': 52},
    'buy_it_now': {'url': 'https://www.ebay.com/b/Headphones/112529/bn_879608?LH_BIN=1', 'pages': 170},
}

# CSV Configuration
CSV_PATH = Path('dataset/ebay_headphones_listings.csv')
TEST_CSV_PATH = Path('dataset/test_sample.csv')

# All CSV columns (40+ fields)
CSV_COLUMNS = [
    # Identification
    'listing_id', 'listing_url', 'scrape_timestamp',
    # Product Details
    'title', 'brand', 'model', 'category', 'headphone_type', 'wireless', 'noise_cancelling',
    # Pricing
    'price', 'currency', 'shipping_price',
    'listing_type', 'bids_count',
    # Condition & Inventory
    'condition', 'quantity_available', 'sold_count',
    # Seller Information
    'seller_username', 'seller_feedback_score', 'seller_positive_percent', 'seller_location',
    # Reviews & Engagement
    'rating', 'reviews_count', 'watchers_count',
    # Shipping & Returns
    'shipping_type', 'returns_accepted',
    # Item Specifics (additional)
    'color'
]

# Rate Limiting Configuration (reduced for parallel processing)
MIN_DELAY = 0.5  # seconds
MAX_DELAY = 1.5  # seconds

# Test mode limits
TEST_MAX_PAGES = 1
TEST_MAX_PRODUCTS = 10

# Parallel Processing Configuration
MAX_WORKERS = 1  # Number of parallel browser instances
BATCH_SIZE = 10  # Process products in batches

# Thread-safe locks
csv_lock = Lock()
stats_lock = Lock()

# Global statistics
stats = {
    'total_processed': 0,
    'total_new': 0,
    'total_updated': 0,
    'total_failed': 0
}

# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def setup_driver():
    """
    Configure and return a Selenium WebDriver with realistic settings.
    
    Returns:
        webdriver.Chrome: Configured Chrome WebDriver instance
    """
    print("Setting up Chrome WebDriver...")
    
    chrome_options = Options()
    chrome_options.add_argument('--window-size=1920,1080')
    chrome_options.add_argument('--disable-blink-features=AutomationControlled')
    chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
    chrome_options.add_experimental_option('useAutomationExtension', False)
    
    # Additional stealth options
    chrome_options.add_argument('--disable-dev-shm-usage')
    chrome_options.add_argument('--no-sandbox')
    chrome_options.add_argument('--start-maximized')
    
    # Realistic user agent
    chrome_options.add_argument('user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
    
    driver = webdriver.Chrome(options=chrome_options)
    
    # Remove webdriver property to appear more human-like
    driver.execute_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    
    # Set page load timeout
    driver.set_page_load_timeout(30)
    
    print("WebDriver ready!")
    return driver


def random_delay():
    """Add random delay between requests for ethical scraping."""
    delay = random.uniform(MIN_DELAY, MAX_DELAY)
    time.sleep(delay)


def extract_listing_id(url):
    """
    Extract eBay listing ID from product URL.
    
    Args:
        url (str): eBay product URL
        
    Returns:
        str: Listing ID or None if not found
    """
    # Extract from /itm/XXXXXXXXX pattern
    match = re.search(r'/itm/(\d+)', url)
    if match:
        return match.group(1)
    
    # Extract from /p/XXXXXXXXX pattern
    match = re.search(r'/p/(\d+)', url)
    if match:
        return match.group(1)
    
    return None


def safe_find_text(soup, selector, attribute=None):
    """
    Safely extract text from BeautifulSoup element.
    
    Args:
        soup: BeautifulSoup object
        selector (str): CSS selector
        attribute (str, optional): HTML attribute to extract instead of text
        
    Returns:
        str or None: Extracted text/attribute or None if not found
    """
    try:
        element = soup.select_one(selector)
        if element:
            if attribute:
                return element.get(attribute, '').strip()
            return element.get_text(strip=True)
    except Exception:
        pass
    return None


def parse_price(price_str):
    """
    Parse price string to extract numeric value and currency.
    
    Args:
        price_str (str): Price string like "US $164.90" or "$50.00"
        
    Returns:
        tuple: (price_float, currency_str) or (None, None)
    """
    if not price_str:
        return None, None
    
    try:
        # Extract currency
        currency = 'USD'  # Default
        if 'US $' in price_str or '$' in price_str:
            currency = 'USD'
        elif '£' in price_str or 'GBP' in price_str:
            currency = 'GBP'
        elif '€' in price_str or 'EUR' in price_str:
            currency = 'EUR'
        
        # Extract numeric value
        price_match = re.search(r'[\d,]+\.?\d*', price_str)
        if price_match:
            price_value = float(price_match.group().replace(',', ''))
            return price_value, currency
    except Exception:
        pass
    
    return None, None


def parse_number(text):
    """
    Extract numeric value from text.
    
    Args:
        text (str): Text containing number
        
    Returns:
        int or None: Extracted number or None
    """
    if not text:
        return None
    
    try:
        match = re.search(r'(\d+)', str(text).replace(',', ''))
        if match:
            return int(match.group(1))
    except Exception:
        pass
    
    return None


def extract_listing_urls(driver, page_url):
    """
    Extract all product URLs from a listing page.
    Handles both eBay browse pages (/b/) and search pages (/sch/).
    
    Args:
        driver: Selenium WebDriver instance
        page_url (str): URL of listing page
        
    Returns:
        list: List of product URLs
    """
    try:
        print(f"  Loading: {page_url}")
        driver.get(page_url)
        
        # Determine if this is a browse page or search page
        is_browse_page = '/b/' in page_url
        
        if is_browse_page:
            # Browse pages use .brwrvr__item-card
            wait_selector = ".brwrvr__item-card"
            link_selector = ".bsig__title__wrapper a"
            print(f"  Detected browse page - using selector: {wait_selector}")
        else:
            # Search pages use li.s-item
            wait_selector = "li.s-item"
            link_selector = "a.s-item__link"
            print(f"  Detected search page - using selector: {wait_selector}")
        
        # Wait for products to load with longer timeout
        try:
            WebDriverWait(driver, 20).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, wait_selector))
            )
            print(f"  ✓ Products loaded")
        except TimeoutException:
            print(f"  Waiting longer for page to load...")
            time.sleep(5)
            # Try fallback - check if ANY products are present
            try:
                WebDriverWait(driver, 15).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, "a[href*='/itm/'], a[href*='/p/']"))
                )
                print(f"  ✓ Products found via fallback selector")
            except TimeoutException:
                print(f"  ✗ No products found after extended wait")
                raise
        
        # Additional wait for dynamic content
        time.sleep(3)
        
        # Parse with BeautifulSoup
        soup = BeautifulSoup(driver.page_source, 'html.parser')
        
        # Find all product links based on page type
        if is_browse_page:
            # Browse pages: find links within item cards
            product_links = soup.select(link_selector)
        else:
            # Search pages: find links with s-item__link class
            product_links = soup.select(link_selector)
        
        # Also try direct URL search as fallback
        if not product_links:
            print(f"  Primary selector found no links, trying fallback...")
            # Find any links containing /itm/ or /p/
            all_links = soup.find_all('a', href=True)
            product_links = [link for link in all_links if '/itm/' in link.get('href', '') or '/p/' in link.get('href', '')]
        
        # Extract and filter URLs
        urls = []
        seen_base_urls = set()
        
        for link in product_links:
            url = link.get('href', '')
            
            # Skip if no href
            if not url:
                continue
            
            # Make absolute URL if relative
            if url.startswith('/'):
                url = 'https://www.ebay.com' + url
            
            # Only include /itm/ or /p/ URLs
            if '/itm/' in url or '/p/' in url:
                # Extract base URL (remove query parameters for deduplication)
                base_url = url.split('?')[0]
                
                # Skip duplicates
                if base_url in seen_base_urls:
                    continue
                
                seen_base_urls.add(base_url)
                urls.append(url)  # Keep full URL with parameters
        
        print(f"  ✓ Found {len(urls)} unique product URLs")
        return urls
        
    except TimeoutException:
        print(f"  ✗ Timeout loading page: {page_url}")
        print(f"  This may be due to eBay's anti-bot detection. Try running again later.")
        return []
    except Exception as e:
        print(f"  ✗ Error extracting URLs: {str(e)}")
        import traceback
        traceback.print_exc()
        return []


def extract_item_specifics(soup):
    """
    Extract item specifics (brand, model, type, etc.) from product page.
    Handles modern eBay structures that don't use .ux-layout-section--itemSpecifics class.
    
    Args:
        soup: BeautifulSoup object of product page
        
    Returns:
        dict: Dictionary of item specifics
    """
    specifics = {}
    
    try:
        # Always search the entire page for dl.ux-labels-values
        # This is what worked in the debug script
        dls = soup.select('dl.ux-labels-values')
        
        if dls:
            print(f"    Found {len(dls)} item specific fields")
            for dl in dls:
                # WORKING selectors from debug script
                label_elem = dl.select_one('.ux-labels-values__labels')
                value_elem = dl.select_one('.ux-labels-values__values')
                
                if label_elem and value_elem:
                    label = label_elem.get_text(strip=True).replace(':', '').lower()
                    value = value_elem.get_text(strip=True)
                    
                    # Map to our fields
                    _map_item_specific(label, value, specifics)
        
        # Try product facts structure for /p/ pages (if nothing found yet)
        if not specifics and soup.select_one('.product-facts'):
            facts_section = soup.select_one('.product-facts')
            rows = facts_section.select('.product-facts__row')
            for row in rows:
                cells = row.select('td')
                if len(cells) >= 2:
                    label = cells[0].get_text(strip=True).lower()
                    value = cells[1].get_text(strip=True)
                    _map_item_specific(label, value, specifics)
    
    except Exception as e:
        print(f"    Error extracting item specifics: {str(e)}")
        import traceback
        traceback.print_exc()
    
    return specifics


def _map_item_specific(label, value, specifics):
    """
    Map an item specific label/value pair to our field names.
    
    Args:
        label (str): Label text (lowercase)
        value (str): Value text
        specifics (dict): Dictionary to update
    """
    # Clean up value - remove array brackets if present
    if value.startswith('[') and value.endswith(']'):
        value = value[1:-1].strip("'\"")
    
    # Brand
    if 'brand' in label or 'marke' in label:
        specifics['brand'] = value
    
    # Model
    elif 'model' in label or 'modell' in label:
        specifics['model'] = value
    
    # Type - map to headphone_type properly
    elif 'type' in label and 'buying' not in label and 'microphone' not in label:
        value_lower = value.lower()
        # specifics['type'] = value  # Removed redundant field
        
        # Only set headphone_type if it's actually a headphone type
        # Skip microphone-related types
        if 'mic' in value_lower or 'built-in' in value_lower:
            pass
        elif 'over' in value_lower and 'ear' in value_lower:
            specifics['headphone_type'] = 'Over-Ear'
        elif 'on' in value_lower and 'ear' in value_lower:
            specifics['headphone_type'] = 'On-Ear'
        elif 'in' in value_lower and 'ear' in value_lower:
            specifics['headphone_type'] = 'In-Ear'
        elif 'earbud' in value_lower:
            specifics['headphone_type'] = 'In-Ear'
        elif 'ear-cup' in value_lower or 'ear cup' in value_lower:
            specifics['headphone_type'] = 'Over-Ear'
        elif 'ear-pad' in value_lower or 'ear pad' in value_lower:
            specifics['headphone_type'] = 'On-Ear'
        elif 'headphone' in value_lower:
            specifics['headphone_type'] = value  # Use the value as-is
    
    # Form factor (alternative to Type)
    elif 'form factor' in label or 'headphone type' in label:
        if 'microphone' not in label and 'mic' not in value.lower():
            specifics['headphone_type'] = value
    
    # Color - clean up value
    elif 'color' in label or 'colour' in label:
        # Remove array notation and quotes
        color = value.replace('[', '').replace(']', '').replace("'", '').replace('"', '').strip()
        specifics['color'] = color
    
    # Connectivity / Wireless
    elif 'connectivity' in label or 'connection' in label or 'wireless' in label:
        value_lower = value.lower()
        specifics['wireless'] = 'wireless' in value_lower or 'bluetooth' in value_lower
        if not specifics.get('wireless'):
            # Check for "wired" explicitly
            specifics['wireless'] = 'wired' not in value_lower and 'cable' not in value_lower
    
    # Features (noise cancelling, etc.)
    elif 'feature' in label or 'active noise' in label:
        if 'noise' in value.lower() and ('cancel' in value.lower() or 'reduction' in value.lower()):
            specifics['noise_cancelling'] = True
    
    # Condition - clean up to just the main value
    elif 'condition' in label:
        # Extract the first part before any colon or long description
        condition_clean = value.split(':')[0].strip()
        # Also cut off at common words that start descriptions
        for cutoff in ['An item', 'A brand-new', 'A new', 'The item']:
            if cutoff in condition_clean:
                condition_clean = condition_clean.split(cutoff)[0].strip()
        # Remove trailing punctuation
        condition_clean = condition_clean.rstrip(':.,;-').strip()
        if condition_clean:
            specifics['condition'] = condition_clean


def extract_product_data(driver, product_url):
    """
    Extract all data fields from a single product page.
    
    Args:
        driver: Selenium WebDriver instance
        product_url (str): URL of product page
        
    Returns:
        dict: Dictionary containing all extracted fields
    """
    data = {col: None for col in CSV_COLUMNS}
    
    try:
        print(f"    Scraping: {product_url}")
        driver.get(product_url)
        
        # Wait for main content
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "h1.x-item-title__mainTitle, h1"))
        )
        
        # Scroll down to trigger lazy loading of item specifics section
        driver.execute_script("window.scrollTo(0, 1000);")
        time.sleep(1)
        driver.execute_script("window.scrollTo(0, 2000);")
        
        # Wait longer for dynamic content (item specifics often lazy loaded)
        time.sleep(3)
        
        # Parse with BeautifulSoup
        soup = BeautifulSoup(driver.page_source, 'html.parser')
        
        # ===== IDENTIFICATION =====
        data['listing_id'] = extract_listing_id(product_url)
        data['listing_url'] = product_url
        data['scrape_timestamp'] = datetime.now().isoformat()
        # Post-processing / extraction for Category
        breadcrumbs = soup.select('.seo-breadcrumb-text span') or \
                     soup.select('.x-breadcrumb-text span') or \
                     soup.select('nav.breadcrumbs ul li span')
        
        if breadcrumbs and len(breadcrumbs) > 0:
            # Usually the last breadcrumb is the item, the one before is the leaf category
            # Or just take the main Category "Headphones" if found, otherwise the most specific one
            data['category'] = breadcrumbs[-1].get_text(strip=True) # Fallback to last known
            # Try to find 'Headphones' or specific category in breadcrumbs
            for bc in breadcrumbs:
                text = bc.get_text(strip=True)
                if 'Headphones' in text or 'Earbuds' in text:
                    data['category'] = text
        else:
            data['category'] = 'Headphones' # Semantic fallback if extraction fails, but try to avoid

        
        # ===== MAIN DETAILS =====
        data['title'] = safe_find_text(soup, 'h1.x-item-title__mainTitle .ux-textspans') or \
                       safe_find_text(soup, 'h1.x-item-title__mainTitle') or \
                       safe_find_text(soup, 'h1')
        
        # Condition - Improved selector
        condition_raw = safe_find_text(soup, '.ux-labels-values--condition .ux-labels-values__values-content span.ux-textspans') or \
                       safe_find_text(soup, '.x-item-condition-value .ux-textspans') or \
                       safe_find_text(soup, '.x-item-condition-text .ux-textspans')
        if condition_raw:
            # Take just the first part before any colon or description
            condition_clean = condition_raw.split(':')[0].strip()
            # Also cut before common description starters
            for cutoff in ['An item', 'A brand-new', 'A new', 'The item', 'This item']:
                if cutoff in condition_clean:
                    condition_clean = condition_clean.split(cutoff)[0].strip()
            condition_clean = condition_clean.rstrip(':.,;-').strip()
            data['condition'] = condition_clean if condition_clean else 'Unknown'
        
        # ===== PRICING =====
        price_text = safe_find_text(soup, '.x-price-primary .ux-textspans') or \
                    safe_find_text(soup, '.x-price-primary')
        
        if price_text:
            price, currency = parse_price(price_text)
            data['price'] = price
            data['currency'] = currency
        

        
        # ===== SHIPPING =====
        # Try multiple selectors for shipping section
        shipping_section = soup.select_one('.ux-labels-values--shipping')
        shipping_text = None
        
        if shipping_section:
            # Try to get the main shipping cost text
            shipping_text = safe_find_text(shipping_section, '.ux-labels-values__values-content span.ux-textspans') or \
                           safe_find_text(shipping_section, '.ux-textspans--BOLD') or \
                           safe_find_text(shipping_section, '.ux-textspans')
        
        # Fallback: look for any shipping-related text
        if not shipping_text:
            all_shipping_spans = soup.select('.ux-labels-values span.ux-textspans')
            for span in all_shipping_spans:
                parent_text = span.parent.get_text() if span.parent else ''
                if 'shipping' in parent_text.lower():
                    shipping_text = span.get_text(strip=True)
                    break
        
        if shipping_text:
            if 'free' in shipping_text.lower():
                data['shipping_price'] = 0.0
                data['shipping_type'] = 'Free'
            elif 'calculated' in shipping_text.lower():
                data['shipping_type'] = 'Calculated'
            else:
                shipping_price, _ = parse_price(shipping_text)
                data['shipping_price'] = shipping_price
                data['shipping_type'] = 'Paid' if shipping_price and shipping_price > 0 else 'Unknown'
        
        # Total price (Redundant - calculated from price + shipping)
        # Removed to avoid redundancy
        

        
        # Returns
        returns_text = safe_find_text(soup, '.ux-labels-values--returns .ux-labels-values__values-content span.ux-textspans') or \
                       safe_find_text(soup, '.ux-labels-values--returns .ux-textspans')
        
        # Fallback: Search for "Returns" or "Return policy" in text
        if not returns_text:
             # Look for any text containing "Returns:" and extract following text?
             # Or check generic labels
             labels = soup.select('.ux-labels-values__labels')
             for label in labels:
                 if 'return' in label.get_text(strip=True).lower():
                     # Get corresponding value
                     parent_row = label.find_parent('div', class_='ux-labels-values') or \
                                  label.find_parent('tr') or \
                                  label.find_parent('dl')
                     if parent_row:
                         val = parent_row.select_one('.ux-labels-values__values') or \
                               parent_row.select_one('td') or \
                               parent_row.select_one('dd')
                         if val:
                             returns_text = val.get_text(strip=True)
                             break

        if returns_text:
            data['returns_accepted'] = 'not accepted' not in returns_text.lower() and 'no returns' not in returns_text.lower()
        
        # ===== INVENTORY =====
        # Quantity Available
        quantity_span = safe_find_text(soup, '.x-quantity__availability span.ux-textspans')
        if quantity_span and 'available' in quantity_span.lower():
             data['quantity_available'] = parse_number(quantity_span)
        
        # Sold Count
        sold_span = safe_find_text(soup, '.x-quantity__availability span.ux-textspans--warning')
        if sold_span:
             data['sold_count'] = parse_number(sold_span)
             
        # Fallback for inventory
        quantity_text = safe_find_text(soup, '.x-quantity__availability .ux-textspans')
        if quantity_text and not data['quantity_available'] and not data['sold_count']:
             # Parse "8 available" or "91 sold"
            if 'available' in quantity_text.lower():
                data['quantity_available'] = parse_number(quantity_text)
            if 'sold' in quantity_text.lower():
                data['sold_count'] = parse_number(quantity_text)
        
        # Watchers
        page_text = soup.get_text()
        watchers_match = re.search(r'(\d+)\s+(?:people\s+)?(?:are\s+)?watching', page_text, re.IGNORECASE)
        if watchers_match:
            data['watchers_count'] = int(watchers_match.group(1))
        
        # ===== SELLER INFORMATION =====
        # Try multiple selectors for seller card (new structure)
        data['seller_username'] = safe_find_text(soup, '.x-seller-info-module .ux-action span') or \
                                 safe_find_text(soup, '.seller-persona__name') or \
                                 safe_find_text(soup, '.x-sellercard-atf__info__about-seller .ux-textspans--BOLD') or \
                                 safe_find_text(soup, '.ux-seller-section__item--seller .ux-textspans--BOLD')
        
        # Get the full seller card text for parsing feedback
        seller_card = soup.select_one('.x-seller-info-module') or \
                     soup.select_one('.seller-persona') or \
                     soup.select_one('.x-sellercard-atf')
        
        if seller_card:
            seller_text = seller_card.get_text()
            
            # Parse feedback score "(12345)" or "(1,234)"
            # Fix: Allow commas in the number
            score_match = re.search(r'\(([\d,]+)\)', seller_text)
            if score_match:
                # Remove commas and convert
                clean_score = score_match.group(1).replace(',', '')
                data['seller_feedback_score'] = int(clean_score)
            
            # Parse positive percent "99.8% positive" or just "99.8%"
            # Fix: More robust regex
            percent_match = re.search(r'([\d\.]+)%\s*(?:positive)?', seller_text, re.IGNORECASE)
            if percent_match:
                try:
                    data['seller_positive_percent'] = float(percent_match.group(1))
                except ValueError:
                    pass
        
        # Seller location - often in shipping section
        # Look for "Located in: City, State, Country" pattern
        location_text = safe_find_text(soup, '.ux-labels-values--location .ux-labels-values__values-content span.ux-textspans')
        if location_text:
            data['seller_location'] = location_text
        else:
            all_text = soup.get_text()
            location_match = re.search(r'Located in:\s*([^\n]+)', all_text, re.IGNORECASE)
            if location_match:
                data['seller_location'] = location_match.group(1).strip()
        
        # ===== LISTING TYPE =====
        # ===== LISTING TYPE & BUYING FORMAT =====
        # Strictly extract from page content using buttons and sections
        
        # Check for Auction indicators
        bid_section = soup.select_one('.x-bid-section')
        bid_button = soup.select_one('#bidBtn_btn') or soup.select_one('a[data-testid="bidBtn_btn"]')
        current_bid_text = safe_find_text(soup, '.x-bid-price__text')
        
        if bid_section or bid_button or (current_bid_text and 'current bid' in current_bid_text.lower()):
            data['listing_type'] = 'Auction'
            

            
            # Bids count
            bids_text = safe_find_text(soup, '.x-bid-count .ux-textspans') or \
                       safe_find_text(soup, 'a.vi-bid-count-link') or \
                       safe_find_text(soup, '.x-bid-count')
            
            if bids_text:
                data['bids_count'] = parse_number(bids_text)
        
        # Check for Buy It Now indicators
        bin_button = soup.select_one('#binBtn_btn') or \
                     soup.select_one('a[data-testid="binBtn_btn"]') or \
                     soup.select_one('input[name="BuyItNow"]')
        
        # Also check for "Add to Cart" which implies fixed price
        cart_button = soup.select_one('#atcBtn_btn') or \
                      soup.select_one('a[data-testid="atcBtn_btn"]')
        
        # Check for "Buy It Now" text in buttons if not found yet
        if not bin_button and not cart_button:
             buttons = soup.select('.x-buybox-cta a, .x-buybox-cta button, .lux-btn')
             for btn in buttons:
                 text = btn.get_text(strip=True).lower()
                 if 'buy it now' in text or 'add to cart' in text:
                     bin_button = True
                     break

        if bin_button or cart_button:
            if data['listing_type'] == 'Auction':
                # Auction with Buy It Now option causes both
                pass 
            else:
                data['listing_type'] = 'Buy It Now'
        
        # Check for Best Offer indicators
        bo_button = soup.select_one('#boBtn_btn') or soup.select_one('a[data-testid="boBtn_btn"]')
        if bo_button:
            # Update listing type to reflect Best Offer
             if not data['listing_type']:
                 data['listing_type'] = 'Best Offer'
             elif 'Best Offer' not in data['listing_type']:
                 data['listing_type'] = f"{data['listing_type']} (Best Offer)"
        
        # Fallback: If price exists and no listing type detected, assume Buy It Now
        if not data['listing_type'] and data['price']:
            if data.get('bids_count'):
                 data['listing_type'] = 'Auction' # Should have been caught, but just in case
            else:
                 data['listing_type'] = 'Buy It Now'

        
        # ===== REVIEWS =====
        rating_text = safe_find_text(soup, '.ux-summary__start--rating') or \
                      safe_find_text(soup, '.x-sellercard-atf__data-item .ux-textspans--BOLD') # Sometimes here for seller? No.
        
        # Fallback: Search for "average rating" aria-label or similar
        if not rating_text:
            star_rating = soup.select_one('div[role="img"][aria-label*="rating"]')
            if star_rating:
                rating_label = star_rating.get('aria-label', '')
                match = re.search(r'([\d\.]+)\s+out of', rating_label)
                if match:
                   data['rating'] = float(match.group(1))

        if not data.get('rating') and rating_text:
             data['rating'] = parse_number(rating_text) # Might fail if it's "4.5"
             try:
                 data['rating'] = float(re.search(r'([\d\.]+)', rating_text).group(1))
             except:
                 pass
        
        reviews_text = safe_find_text(soup, '.ux-summary__count') or \
                       safe_find_text(soup, 'a[href*="#rwid"]') # Link to reviews
        
        if reviews_text:
            data['reviews_count'] = parse_number(reviews_text)
        
        #===== ITEM SPECIFICS =====
        specifics = extract_item_specifics(soup)
        if specifics:
            print(f"    ✓ Extracted {len(specifics)} item specifics: {list(specifics.keys())}")
        else:
            print(f"    ✗ No item specifics extracted!")
        data.update(specifics)
        
        print(f"    ✓ Extracted: {data['title'][:50]}...")
        
    except TimeoutException:
        print(f"    ✗ Timeout loading product: {product_url}")
    except Exception as e:
        print(f"    ✗ Error scraping product: {str(e)}")
    
    return data


def load_existing_data(csv_path):
    """
    Load existing CSV data if it exists.
    
    Args:
        csv_path (Path): Path to CSV file
        
    Returns:
        pd.DataFrame: Existing data or empty DataFrame
    """
    if csv_path.exists():
        try:
            print(f"Loading existing data from {csv_path}...")
            df = pd.read_csv(csv_path)
            
            # Check if DataFrame is empty or has no columns
            if df.empty or len(df.columns) == 0:
                print("CSV file is empty. Starting fresh.")
                return pd.DataFrame(columns=CSV_COLUMNS)
            
            print(f"Loaded {len(df)} existing records")
            return df
        except pd.errors.EmptyDataError:
            print("CSV file is empty or corrupted. Starting fresh.")
            return pd.DataFrame(columns=CSV_COLUMNS)
        except Exception as e:
            print(f"Error loading CSV: {str(e)}. Starting fresh.")
            return pd.DataFrame(columns=CSV_COLUMNS)
    else:
        print("No existing data found. Starting fresh.")
        return pd.DataFrame(columns=CSV_COLUMNS)


def save_to_csv(data, csv_path):
    """
    Thread-safe save or update product data in CSV file.
    
    Args:
        data (dict): Product data dictionary
        csv_path (Path): Path to CSV file
    """
    with csv_lock:
        # Ensure directory exists
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Load existing data
        if csv_path.exists():
            df = pd.read_csv(csv_path)
        else:
            df = pd.DataFrame(columns=CSV_COLUMNS)
        
        # Check if listing already exists
        listing_id = data.get('listing_id')
        is_update = False
        
        if listing_id and listing_id in df['listing_id'].values:
            # Update existing row
            idx = df[df['listing_id'] == listing_id].index[0]
            
            # Only update fields that are None in existing data
            for col in CSV_COLUMNS:
                if pd.isna(df.loc[idx, col]) and data.get(col) is not None:
                    df.loc[idx, col] = data[col]
            
            is_update = True
        else:
            # Append new row
            df = pd.concat([df, pd.DataFrame([data])], ignore_index=True)
        
        # Save to CSV
        df.to_csv(csv_path, index=False)
        
        return is_update


def update_stats(new=False, updated=False, failed=False):
    """Thread-safe statistics update."""
    with stats_lock:
        stats['total_processed'] += 1
        if new:
            stats['total_new'] += 1
        if updated:
            stats['total_updated'] += 1
        if failed:
            stats['total_failed'] += 1


def scrape_product_worker(product_url, csv_path, processed_urls):
    """
    Worker function to scrape a single product (runs in parallel).
    
    Args:
        product_url (str): URL of product to scrape
        csv_path (Path): Path to CSV file
        processed_urls (set): Set of already processed URLs
        
    Returns:
        tuple: (success, is_new, url)
    """
    # Check if already processed
    if product_url in processed_urls:
        return False, False, product_url
    
    # Create a new driver for this thread
    driver = setup_driver()
    
    try:
        # Extract product data
        product_data = extract_product_data(driver, product_url)
        
        # Save to CSV
        if product_data['listing_id']:
            is_update = save_to_csv(product_data, csv_path)
            update_stats(new=not is_update, updated=is_update)
            processed_urls.add(product_url)
            return True, not is_update, product_url
        else:
            update_stats(failed=True)
            return False, False, product_url
            
    except Exception as e:
        print(f"    ✗ Worker error for {product_url}: {str(e)}")
        update_stats(failed=True)
        return False, False, product_url
    finally:
        driver.quit()


def scrape_products_parallel(product_urls, csv_path, processed_urls, max_workers=MAX_WORKERS):
    """
    Scrape multiple products in parallel using ThreadPoolExecutor.
    
    Args:
        product_urls (list): List of product URLs to scrape
        csv_path (Path): Path to CSV file
        processed_urls (set): Set of already processed URLs
        max_workers (int): Number of parallel workers
        
    Returns:
        int: Number of successfully scraped products
    """
    successful = 0
    
    # Filter out already processed URLs
    urls_to_scrape = [url for url in product_urls if url not in processed_urls]
    
    if not urls_to_scrape:
        print("  All products already processed.")
        return 0
    
    print(f"  Scraping {len(urls_to_scrape)} products with {max_workers} parallel workers...")
    
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        # Submit all tasks
        future_to_url = {
            executor.submit(scrape_product_worker, url, csv_path, processed_urls): url 
            for url in urls_to_scrape
        }
        
        # Process completed tasks
        for future in as_completed(future_to_url):
            url = future_to_url[future]
            try:
                success, is_new, _ = future.result()
                if success:
                    successful += 1
                    status = "NEW" if is_new else "UPDATED"
                    print(f"    ✓ [{status}] {url[:80]}...")
                    
                    # Small delay to be respectful
                    time.sleep(0.5)
                    
            except Exception as e:
                print(f"    ✗ Failed {url}: {str(e)}")
    
    return successful


# ============================================================================
# MAIN EXECUTION
# ============================================================================

def main():
    """Main execution function."""
    
    print("="*80)
    print("eBay Headphones Web Scraper")
    print("="*80)
    
    if TEST_MODE:
        print("\n*** RUNNING IN TEST MODE ***")
        print(f"Will scrape only first page of first category (max {TEST_MAX_PRODUCTS} products)")
        csv_path = TEST_CSV_PATH
    else:
        print("\n*** RUNNING FULL SCRAPE ***")
        print("This will take several hours. Press Ctrl+C to stop.")
        csv_path = CSV_PATH
    
    print(f"Output CSV: {csv_path}")
    print("="*80)
    
    # Setup driver for URL extraction only
    driver = setup_driver()
    processed_urls = set()
    
    try:
        # Load existing data
        existing_data = load_existing_data(csv_path)
        if not existing_data.empty:
            processed_urls = set(existing_data['listing_url'].dropna().values)
            print(f"Already processed {len(processed_urls)} URLs\n")
        
        # Iterate through categories
        categories_to_process = list(CATEGORY_URLS.items())
        
        if TEST_MODE:
            # In test mode, only process first category
            categories_to_process = categories_to_process[:1]
        
        for category_name, config in categories_to_process:
            base_url = config['url']
            max_pages = config['pages']
            
            if TEST_MODE:
                max_pages = TEST_MAX_PAGES
            
            print(f"\n{'='*80}")
            print(f"Category: {category_name.upper()}")
            print(f"Pages to scrape: {max_pages}")
            print(f"{'='*80}\n")
            
            for page_num in range(1, max_pages + 1):
                # Build page URL
                if '?' in base_url:
                    page_url = f"{base_url}&_pgn={page_num}&mag=1&rt=nc"
                else:
                    page_url = f"{base_url}?_pgn={page_num}&mag=1&rt=nc"
                
                print(f"\n[Page {page_num}/{max_pages}]")
                
                # Extract product URLs from listing page
                product_urls = extract_listing_urls(driver, page_url)
                
                if not product_urls:
                    print("  No products found. Skipping page.")
                    continue
                
                # Apply test mode limit
                if TEST_MODE:
                    product_urls = product_urls[:TEST_MAX_PRODUCTS]
                
                # Scrape products in parallel
                scraped = scrape_products_parallel(product_urls, csv_path, processed_urls)
                
                print(f"  ✓ Page {page_num} complete: {scraped}/{len(product_urls)} products scraped")
                print(f"  Stats: {stats['total_new']} new, {stats['total_updated']} updated, {stats['total_failed']} failed")
                
                # Test mode limit check
                if TEST_MODE and stats['total_processed'] >= TEST_MAX_PRODUCTS:
                    print(f"\n*** Test mode limit reached ({TEST_MAX_PRODUCTS} products) ***")
                    break
                
                # Small delay between pages
                time.sleep(2)
            
            # Test mode limit check (break category loop)
            if TEST_MODE and stats['total_processed'] >= TEST_MAX_PRODUCTS:
                break
        
        print("\n" + "="*80)
        print("SCRAPING COMPLETE!")
        print(f"Total processed: {stats['total_processed']}")
        print(f"  - New records: {stats['total_new']}")
        print(f"  - Updated records: {stats['total_updated']}")
        print(f"  - Failed: {stats['total_failed']}")
        print(f"Output saved to: {csv_path}")
        print("="*80)
        
    except KeyboardInterrupt:
        print("\n\n*** Scraping interrupted by user ***")
        print(f"Progress saved to: {csv_path}")
        print(f"Products processed: {stats['total_processed']} (New: {stats['total_new']}, Updated: {stats['total_updated']})")
    
    except Exception as e:
        print(f"\n\n*** ERROR: {str(e)} ***")
        import traceback
        traceback.print_exc()
    
    finally:
        print("\nClosing browser...")
        driver.quit()
        print("Done!")


if __name__ == "__main__":
    main()
