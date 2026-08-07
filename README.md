# Virtus Bologna Biglietti Bot

Bot Telegram che monitora automaticamente i contenuti ticketing della Virtus Bologna e invia notifiche quando:
- escono nuove news rilevanti su biglietteria/accrediti/abbonamenti dal feed ufficiale;
- cambia la pagina ufficiale di acquisto biglietti/accrediti.

## Flusso

Virtus Feed + Pagina Ticketing -> Scraper Python -> Telegram + GitHub Gist (stato)

## Stack

- Python + BeautifulSoup
- GitHub Actions (ogni 3 ore)
- GitHub Gist per deduplica stato
- Telegram Bot API
- Docker

## Secrets richiesti (GitHub Actions)

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`
- `GHA_GIST_TOKEN`
- `GIST_ID`

## Esecuzione locale

```bash
pip install -r requirements.txt
export TELEGRAM_BOT_TOKEN=xxx
export TELEGRAM_CHAT_ID=xxx
export GHA_GIST_TOKEN=xxx
export GIST_ID=xxx
python scraper.py --dry-run
```

## Docker

```bash
docker build -t virtus-biglietti-bot .
docker run -e TELEGRAM_BOT_TOKEN=xxx \
           -e TELEGRAM_CHAT_ID=xxx \
           -e GHA_GIST_TOKEN=xxx \
           -e GIST_ID=xxx \
           virtus-biglietti-bot
```

## Disattivazione / Attivazione Scan

- **GitHub Actions (automatico)**: la schedule cron in `.github/workflows/scraper.yml` è commentata per disattivare l'esecuzione automatica programmata. Per riattivare lo scan ogni 3 ore, decommentare il blocco `schedule`.
- **Variabile d'ambiente**: imposta `DISABLE_SCAN=true` per disabilitare lo scan anche se lo script viene avviato.
- **CLI**: usa il flag `--disable-scan` per saltare l'esecuzione.

## Struttura

- `scraper.py`: logica scraping + notifiche + stato Gist
- `.github/workflows/scraper.yml`: pipeline schedulata
- `Dockerfile`: container runtime
- `requirements.txt`: dipendenze Python

