# Competitor Reviews Scraper

Scrapes iOS and Android app store reviews for competitor analysis. Fetches reviews from Apple App Store and Google Play Store, stores them in SQLite, and exports to CSV.

## Features

- 📱 Scrapes reviews from iOS (Apple App Store) and Android (Google Play Store)
- 🌍 Multi-country support (configure any countries)
- 💾 Stores reviews in SQLite database (`reviews.db`)
- 📊 Generates stats (average ratings, low-rating percentage)
- 📤 Exports to CSV for analysis
- ⚙️ Configurable via `config.yaml`

## Installation

### Prerequisites
- Python 3.8+
- pip

### Setup

1. Clone the repository:
```bash
git clone https://github.com/AmineMerad/competitor-reviews.git
cd competitor-reviews
```

2. Create a virtual environment:
```bash
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. Install dependencies:
```bash
pip install -r requirements.txt
```

## Configuration

Edit `config.yaml` to specify which competitors and countries to track:

```yaml
defaults:
  ios_countries: [us, gb, ae, my, sa]      # Countries for iOS
  android_countries: [us, gb, ae, my, sa]  # Countries for Android
  android_lang: en
  ios_max_pages: 10         # Apple RSS feed (max 10 pages ~ 500 reviews)
  android_max_reviews: 500  # Reviews per country on Android

competitors:
  - name: Wahed
    ios_id: "1440724971"           # Find in App Store URL: id1440724971
    android_package: com.wahed.mobile  # Find in Play Store URL: ?id=com.wahed.mobile
```

**How to find app IDs:**
- **iOS**: Go to app on App Store, find `id` in URL (e.g., `id1440724971`)
- **Android**: Go to app on Play Store, find package name in URL (e.g., `?id=com.wahed.mobile`)

## Usage

### 1. Fetch Reviews
Pulls the latest reviews into `reviews.db`:

```bash
python reviews.py fetch
```

Output shows reviews fetched per competitor/country/platform.

### 2. View Stats (Last 30 Days)
Shows average ratings and percentage of low ratings (1-2 stars):

```bash
python reviews.py stats --days 30
```

Example output:
```
competitor  store         n    avg   %1-2★   (last 30 days)
Moomoo      ios          77   4.47    10.4
Wahed       ios           7   1.14   100.0
Betterment  android       8   2.25    75.0
```

### 3. Export to CSV
Exports all reviews to `reviews.csv` for further analysis:

```bash
python reviews.py export reviews.csv
```

CSV columns: `store`, `review_id`, `competitor`, `app_id`, `country`, `rating`, `title`, `text`, `author`, `app_version`, `review_date`, `thumbs_up`, `developer_reply`, `fetched_at`

## Workflow Example

```bash
# 1. Activate venv
source venv/bin/activate

# 2. Fetch latest reviews
python reviews.py fetch

# 3. Check stats
python reviews.py stats --days 30

# 4. Export to CSV
python reviews.py export reviews.csv

# 5. Analyze reviews.csv in your tool of choice
```

## Output Files

- **`reviews.db`** - SQLite database with all reviews (created by `fetch`)
- **`reviews.csv`** - CSV export of all reviews (created by `export`)

## Notes

- Reviews are stored in SQLite to avoid re-fetching
- Each run of `fetch` adds new reviews without duplicating old ones
- Android reviews are limited to ~500 per country (API constraint)
- iOS reviews are limited to ~500 per country (Apple RSS feed constraint)
- Stats can be filtered by `--days` parameter

## Dependencies

- `requests` - HTTP requests
- `pyyaml` - Config parsing
- `google-play-scraper` - Android Play Store scraping
- `anthropic` - For the `digest` command (optional)

## License

MIT
