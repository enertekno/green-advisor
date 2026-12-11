name: Agente Enertekno Multi-Canale

on:
  schedule:
    # 08:30, 12:00 e 17:30 ora italiana invernale (07:30, 11:00, 16:30 UTC)
    - cron: '30 7,16 * * 1-5'
    - cron: '0 11 * * 1-5'
  workflow_dispatch:

permissions:
  contents: write

jobs:
  run-agent:
    runs-on: ubuntu-latest

    steps:
      - name: Scarica il repository
        uses: actions/checkout@v4

      - name: Configura Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'

      - name: Installa le dipendenze
        run: |
          python -m pip install --upgrade pip
          pip install requests feedparser beautifulsoup4 google-genai pillow tzdata

      - name: Avvia l'Agente
        env:
          GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}
          TELEGRAM_BOT_TOKEN: ${{ secrets.TELEGRAM_BOT_TOKEN }}
          LINKEDIN_ACCESS_TOKEN: ${{ secrets.LINKEDIN_ACCESS_TOKEN }}
          LINKEDIN_PERSON_URN: ${{ secrets.LINKEDIN_PERSON_URN }}
          FB_PAGE_ID: ${{ secrets.FB_PAGE_ID }}
          FB_PAGE_ACCESS_TOKEN: ${{ secrets.FB_PAGE_ACCESS_TOKEN }}
        run: python agent.py

      - name: Salva il database storico e i post manuali
        run: |
          git config --local user.email "github-actions[bot]@users.noreply.github.com"
          git config --local user.name "github-actions[bot]"
          git add storico.db
          git add -A manual_posts/ published/ 2>/dev/null || true
          git diff --quiet && git diff --staged --quiet || (git commit -m "Aggiornamento storico.db e post manuali" && git push)
