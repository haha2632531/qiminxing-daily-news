# qiminxing 每日资讯（news-01 自动替换）

每天早上 7 点（北京时间），服务器自动把 https://hbqmx.eu.org/pages/news-01.html
换成当天的文章。文章本身由 Muse 每天早上 6 点写好并提交到这个仓库。

## 每天的流程

1. 06:00 Muse 定时任务：查最新财税、工商政策，写一篇新文章，提交为
   `articles/YYYY-MM-DD.json`（没有新政策的日子写一篇实务提醒）。
2. 07:00 服务器 cron（root）运行 `update_daily_news.sh`：
   `git pull` 拉取当天文章 → `build_news.py` 按现有模板重新生成
   `news-01.html`，并同步首页资讯列表、其他资讯页侧栏、网站地图和
   `sitemap.xml` 的更新时间 → 调 `api/seo_push.php indexnow` 通知 Bing。
3. 生成的文件自动设为 `www:www`、`644`，和站内其他文件一致。

## 目录

- `articles/`：每天一篇文章的 JSON（日期命名），含标题、摘要、正文小节、
  实务提示和政策依据。
- `build_news.py`：用文章 JSON 重建 `news-01.html` 及相关引用。用法：
  `python3 build_news.py --site /www/wwwroot/hbqmx.eu.org --article articles/YYYY-MM-DD.json`
- `update_daily_news.sh`：服务器每天定时执行的入口。

## 服务器一次性安装

```bash
sudo mkdir -p /opt/qmx-daily-news
sudo git clone https://github.com/haha2632531/qiminxing-daily-news.git /opt/qmx-daily-news
sudo chmod +x /opt/qmx-daily-news/update_daily_news.sh
# 先手动跑一次验证（用当天已有的文章）：
sudo /opt/qmx-daily-news/update_daily_news.sh
# 加入 root 的定时任务，每天 07:00 执行：
( sudo crontab -l 2>/dev/null; echo "0 7 * * * /opt/qmx-daily-news/update_daily_news.sh >> /var/log/qmx-daily-news.log 2>&1" ) | sudo crontab -
```

## 回滚

某天文章有问题，用前一天的 JSON 重新生成即可：

```bash
cd /opt/qmx-daily-news && git pull --quiet
sudo python3 build_news.py --site /www/wwwroot/hbqmx.eu.org --article articles/YYYY-MM-DD.json
sudo -u www php /www/wwwroot/hbqmx.eu.org/api/seo_push.php indexnow
```

## 注意

- 文章内容以财政部、税务总局等官方口径为准，每篇都注明政策依据；
  没有新政策的日子写实务类文章，不断更。
- 同一个地址内容天天换，搜索引擎会按频繁更新处理，适合首页“每日资讯”
  的定位，但单篇攒不起长期排名——这是替换方案本身的特点。
