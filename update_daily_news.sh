#!/bin/bash
# Daily qiminxing news-01 update. Runs on the Baota server as root, 07:00 CST.
# Pulls today's article JSON from GitHub and rebuilds pages/news-01.html.
set -e
REPO_DIR=/opt/qmx-daily-news
SITE=/www/wwwroot/hbqmx.eu.org
TODAY=$(date +%F)
cd "$REPO_DIR"
git pull --quiet --ff-only origin main || git pull --quiet --ff-only origin master
if [ ! -f "articles/$TODAY.json" ]; then
  echo "no article for $TODAY, keeping current page"
  exit 0
fi
python3 build_news.py --site "$SITE" --article "articles/$TODAY.json"
sudo -u www php "$SITE/api/seo_push.php" indexnow
echo "updated news-01 for $TODAY"
