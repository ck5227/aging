# 抗老實證筆記

年紀會變，活力可以練。

- 文章來源：Blogger 網誌的公開資訊提供（發文流程不變）。
- `build.py` 把文章排成靜態網站，輸出到 `_site/`。
- GitHub Actions 每天自動重建並部署到 GitHub Pages，也可在 Actions 頁手動執行。
- 網站網址由 repo 變數 `SITE_URL` 決定（未設定時為 `https://aging.tox.tw`）。

本機預覽：

```
python build.py
python -m http.server 8766 --directory _site
```
