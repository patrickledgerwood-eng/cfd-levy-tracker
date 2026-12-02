# CfD levy tracker (Streamlit)

Live GB CfD levy (actual CfD payments / actual eligible demand), strike and capture prices, day-ahead baseload
and capture rate, pulled straight from the LCCC Data Portal. Data is cached for 6 hours, so it updates itself:
the first visit after the cache expires pulls fresh data (about 15 seconds), later visits are instant.

## Deploy on Streamlit Community Cloud (about 5 minutes)
1. Create a **public** GitHub repository and upload these files (app.py, cfd_levy_pipeline.py, requirements.txt,
   and the .streamlit folder) to the top level of the main branch.
2. Go to share.streamlit.io, sign in with GitHub, click **Create app**, then "Deploy a public app from GitHub".
3. Repository: your repo. Branch: main. Main file path: app.py.
4. App URL: choose a subdomain, e.g. `cfd-levy-tracker` (gives cfd-levy-tracker.streamlit.app).
5. Click **Deploy**. First build takes 2 to 3 minutes. Share the link; viewers need no account.

## Behaviour to know
- The app sleeps after 12 hours without visitors. The next visitor clicks "wake up" and waits about a minute.
- "Refresh now" in the sidebar forces a fresh pull from LCCC.
- To change anything, edit the files on GitHub; the app redeploys itself within a minute.

## Run locally
```
pip install -r requirements.txt
streamlit run app.py
```

## Files
- `app.py`: the app (metrics, monthly levy, strike vs capture, technology table, daily chart, method).
- `cfd_levy_pipeline.py`: pulls three LCCC datasets via the CKAN API (the bulk-download endpoint returns 403).
- `.streamlit/config.toml`: theme colours. Brand colours are also at the top of app.py.

Credit the LCCC Data Portal as the source (the app does) and check its terms before publishing.
