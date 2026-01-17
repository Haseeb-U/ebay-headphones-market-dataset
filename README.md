# eBay Headphones Web Scraper

Automated web scraper for collecting comprehensive headphone listings data from eBay.

## Features

- ✅ Scrapes 20+ eBay category/brand pages with full pagination support
- ✅ Extracts 40+ data fields per product (pricing, specs, seller info, etc.)
- ✅ Intelligent duplicate handling - updates incomplete records
- ✅ Ethical scraping with rate limiting (2-5 second delays)
- ✅ Test mode for quick validation
- ✅ Resume capability - picks up where it left off
- ✅ Anti-bot detection countermeasures

## Installation

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Ensure Chrome browser is installed** (required for Selenium WebDriver)

## Usage

### Test Mode (Recommended First Run)

Scrape only the first page of one category (max 10 products) to validate everything works:

```bash
python notebooks/01_web_scraping.py --test
```

Output: `dataset/test_sample.csv`

### Full Scrape

⚠️ **Warning**: This will take several hours due to rate limiting and thousands of pages to scrape.

```bash
python notebooks/01_web_scraping.py
```

Output: `dataset/ebay_headphones_listings.csv`

### Data Validation

After scraping, validate data quality:

```bash
python notebooks/validate_data.py
```

Or for test data:

```bash
python notebooks/validate_data.py dataset/test_sample.csv
```

## Data Fields (40+)

The scraper extracts the following fields for each listing:

### Identification
- `listing_id` - eBay item ID
- `listing_url` - Full product URL
- `scrape_timestamp` - When data was collected

### Product Details
- `title`, `brand`, `model`, `category`
- `headphone_type` - Over-Ear / On-Ear / In-Ear
- `wireless`, `noise_cancelling` - Boolean features
- `type`, `color` - Additional attributes

### Pricing
- `price`, `currency`, `shipping_price`, `total_price`
- `original_price`, `discount_percent`
- `listing_type`, `buying_format`
- `auction_time_left`, `bids_count`

### Condition & Inventory
- `condition` - New / Used / Refurbished / Open Box
- `quantity_available`, `sold_count`

### Seller Information
- `seller_username`, `seller_feedback_score`
- `seller_positive_percent`, `seller_location`

### Reviews & Engagement
- `rating`, `reviews_count`, `watchers_count`

### Shipping & Returns
- `shipping_type`, `estimated_delivery`, `returns_accepted`

## How It Works

### Phase 1: Listing Page Crawl
- Visits each category/brand page across all pagination
- Extracts product URLs (links containing `/itm/` or `/p/`)

### Phase 2: Product Detail Scrape  
- Visits each product URL
- Extracts all 40+ fields using CSS selectors
- Saves to CSV with duplicate detection

### Duplicate Handling
- Uses `listing_id` as unique identifier
- If product already exists in CSV:
  - **Complete data**: Skip
  - **Missing fields**: Update with new data
- If new product: Append to CSV

### Rate Limiting
- Random 2-5 second delays between requests
- Prevents overwhelming eBay's servers
- Reduces risk of IP blocking

## Troubleshooting

### "Timeout loading page" Error

This is usually due to eBay's anti-bot detection. Try:

1. **Run in test mode first** to verify Chrome WebDriver works
2. **Increase delays** - Edit `MIN_DELAY` and `MAX_DELAY` in the script
3. **Use VPN** if your IP is rate-limited
4. **Manual intervention** - If CAPTCHA appears, solve it manually in the browser

### "No products found" Error

Possible causes:
- eBay changed their HTML structure (update CSS selectors)
- Network connectivity issues
- eBay blocking automated access

### Chrome WebDriver Issues

Install/update ChromeDriver:
```bash
# Windows (using scoop)
scoop install chromedriver

# Or download manually
https://chromedriver.chromium.org/
```

## Project Structure

```
ebay-headphones-market-dataset/
├── notebooks/
│   ├── 01_web_scraping.py      # Main scraper script
│   └── validate_data.py         # Data validation script
├── dataset/
│   ├── ebay_headphones_listings.csv  # Full scrape output
│   └── test_sample.csv               # Test mode output
└── requirements.txt             # Python dependencies
```

## Scraping Configuration

Edit these constants in `01_web_scraping.py`:

```python
# Rate limiting
MIN_DELAY = 2  # seconds
MAX_DELAY = 5  # seconds

# Test mode limits
TEST_MAX_PAGES = 1
TEST_MAX_PRODUCTS = 10

# Category URLs (add/remove as needed)
CATEGORY_URLS = {
    'all_headphones': {...},
    'bose': {...},
    # ... etc
}
```

## Legal & Ethical Considerations

⚠️ **Important**:
- Respect eBay's Terms of Service and robots.txt
- This scraper is for research/educational purposes only
- Rate limiting is implemented to be respectful to eBay's servers
- Do not use scraped data for commercial purposes without permission

## Known Limitations

- No CAPTCHA solving (requires manual intervention)
- Sequential processing (not parallel)
- Single IP address (no proxy rotation)
- May encounter rate limiting on large scrapes

## Future Enhancements

- [ ] Add proxy rotation for large-scale scraping
- [ ] Implement parallel processing for faster scraping
- [ ] Add CAPTCHA solver integration
- [ ] Create incremental update mode (only new listings)
- [ ] Add database storage option (in addition to CSV)

## Support

If you encounter issues:

1. Check the console output for specific error messages
2. Run in test mode to isolate the problem
3. Verify Chrome and ChromeDriver are up to date
4. Check network connectivity

## License

For educational and research purposes only. Respect eBay's Terms of Service.
