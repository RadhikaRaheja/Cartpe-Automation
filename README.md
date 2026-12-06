# CartPe post queue

A small GitHub Pages site that lists products from your CartPe stores, shows what you have already posted and what is left, and prepares each WhatsApp message for you. You choose the community group and tap send yourself.

## Set up (about 10 minutes)

1. Create a new GitHub repository and upload everything in this folder.
2. Settings → Pages → Build from branch → `main` / root. Your site appears at `https://<you>.github.io/<repo>/`.
3. Settings → Actions → General → Workflow permissions → **Read and write permissions**.
4. Actions tab → **Refresh products** → Run workflow. It reads every store in `stores.json` and fills `data/products.json`. It then repeats every 6 hours.
5. Open your site. Use **Post next**, tap **Open WhatsApp**, choose the community group, send, then **Mark posted & next**.

## Notes

- Posted marks are saved in the browser you use. Use Settings → Export to back them up or move them to another device.
- Edit the message wording in Settings → Message template.
- To add or remove stores, edit `stores.json`.
- If a store shows 0 products, the Action saves a screenshot and the page HTML in the `debug` artifact of that run. Send them to Claude and the product detection can be adjusted.
- Run locally: `pip install -r requirements.txt && python -m playwright install chromium && python scripts/scrape.py --debug`
