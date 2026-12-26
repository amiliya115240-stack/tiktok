# TikTok Multi-Keyword & Hashtag RSS Generator

Generates a public RSS 2.0 XML feed (`docs/rss.xml`) from multiple TikTok hashtags and keyword search queries using GitHub Actions + Apify's free monthly credits ($5/mo), hosted for free via GitHub Pages.

## Setup

1. **Edit `config.json`** with your target `hashtags` (without `#`) and `search_queries`.
2. **Push this repository to GitHub.**
3. **Add your Apify Token:**
   - Sign in at [console.apify.com](https://console.apify.com/) and copy your API token.
   - In your GitHub repository go to **Settings > Secrets and variables > Actions** and add `APIFY_TOKEN`.
4. **Enable GitHub Pages:**
   - Go to **Settings > Pages**.
   - Under **Build and deployment**, set **Source** to **Deploy from a branch**, select `main`, and choose `/docs`.
5. **Run the workflow:**
   - Go to the **Actions** tab -> **Update TikTok RSS Feed** -> **Run workflow**.
   - Once finished, your live feed URL will be:
     `https://<your-username>.github.io/<repo-name>/rss.xml`

## Free Credit Note

Apify's free tier includes **$5/month** in credits (~$3.70 per 1,000 results on `clockworks/tiktok-scraper`). With the default schedule (`once daily` at `08:00 UTC`) and `results_per_page: 10` across 3 queries, monthly usage is ~900 results (~$3.33), staying within the free tier. Adjust `results_per_page` and the `cron` schedule carefully if you add more keywords.
