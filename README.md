# Agentic AI Trading Bot

**[Live demo on GitHub Pages](https://legendaryakshat.github.io/Agentic-AI-Trading-Bot/)** · [Streamlit version](https://lktnbkyimwpwvza8ibwuxe.streamlit.app/)

Replay synthetic AAPL data and explore simulated fills, signals, and the effect of execution costs.

[![Animated AAPL replay showing the cost slider moving from 0 to 50 bps and the equity curve updating](pictures/demo-cost-replay.gif)](https://legendaryakshat.github.io/Agentic-AI-Trading-Bot/)

This research project turns news and Reddit sentiment into trading signals and
simulates orders locally. Saved sentiment and market prices let you run a full
paper session without API keys. The report includes signals, fills, cash, open
positions, marked equity, and maximum drawdown.

## Run a paper session

From the repository root with Python 3.12:

```sh
python -m pip install pandas
python main.py --output paper-report.json
python -m unittest discover -s tests -v
```

Runs without an account database start with a fresh account. By default the bot builds features
from the checked-in JSON files. Pass `--input` to use a feature CSV instead.
Paper mode expects one observation per ticker and fills orders at that snapshot.
The saved data is a historical example. The report can be read directly as JSON.

The strategy averages per-ticker sentiment on a fixed scale from 0 to 2.
A score of at least 1.5 signals BUY, a score of at most 0.5 signals SELL, and
other scores signal HOLD. The simulator uses whole units, buys with available cash,
and sells existing holdings. Buys are sized against a fraction of marked equity.
The defaults are 10,000 in cash, a 10% allocation per symbol, and a 10 basis point
adverse price adjustment on each fill. Set these with `--cash`, `--max-position`,
and `--cost-bps`. Use inputs denominated in a common currency.

## Backtest

```sh
python main.py backtest --input history.csv --output backtest-report.json
```

Provide `ticker,timestamp,price,avg_sentiment` columns with repeated observations
per ticker. Use ISO 8601 times and scores available at the time of each quote.
Naive timestamps are interpreted as UTC. A signal fills at the next observation
for its ticker, with final unfilled signals excluded from trades. Positions
are valued at the last observed price. Use point-in-time sentiment and prices
to avoid look-ahead bias. The checked-in snapshot cannot measure historical performance.

## Refresh the paper inputs

Install the optional API dependencies with `python -m pip install -r requirements.txt`.
Set `OPENAI_API_KEY`, plus `NEWS_API_KEY` and/or `REDDIT_CLIENT_ID` and
`REDDIT_CLIENT_SECRET` for the ingestion sources you want to refresh.

```sh
python -m ingestion.news
python -m ingestion.reddit
python main.py sentiment
python -m market.price_fetcher
python main.py --output paper-report.json
```

These commands replace the respective saved datasets. Twitter ingestion is a
standalone utility that writes SQLite data. ## Persistent local account

```sh
python main.py --account-db paper.sqlite3 --output paper-report.json
python main.py --account-db paper.sqlite3 --input next-snapshot.csv
```

Use one snapshot per invocation. New quotes must be later than the latest saved
timestamp. Identical quotes are idempotent. Edited historical quotes and changes
to cash, allocation, cost, or model are rejected for an existing account.
The database stores the quotes, complete trade history, cash and marked holdings.

## Alpaca paper account

Set `APCA_API_KEY_ID` and `APCA_API_SECRET_KEY` in your environment or in `.env`.
The adapter uses the [Alpaca paper endpoint](https://docs.alpaca.markets/us/docs/paper-trading).
Review local signals before submitting an explicit paper order. Alpaca manages
its own cash, positions and orders separately from the local SQLite simulator.

```sh
python main.py broker-status --output broker-report.json
python main.py broker-order --symbol AAPL --side buy --quantity 1 --order-id demo-001
```

Use a unique client ID for each intended order. If a submission times out, retry
with the same ID to recover the existing order when Alpaca has accepted it.
Run broker-status again to refresh order and fill status.

## XGBoost

Install requirements first. Provide a training CSV with `timestamp,price,avg_sentiment,label,label_end`.
Labels must be SELL, HOLD or BUY and derived from subsequent outcomes.
Set label_end to the latest timestamp used to calculate each label. Training
excludes labels reaching the validation period. The supplied snapshot has
no historical outcome labels, so bring your own historical training data.

```sh
python -m models.xgboost_model --mode train --input labeled-history.csv --model strategy.json
python main.py backtest --input validation-history.csv --model strategy.json
python main.py --input next-snapshot.csv --model strategy.json --account-db model-paper.sqlite3
```

Model predictions accept quotes at or after the recorded validation cutoff.
Use a later independent period to assess performance after selecting a model.

## Dashboard

```sh
python -m streamlit run dashboard.py -- paper.sqlite3
```

Pass a local JSON report, the SQLite account, or the JSON from broker-status as
the source. The dashboard is read-only. Refresh it after updating the source.

## Run XGBoost against Alpaca paper

Train a model as described above and supply a current feature snapshot. Quote
timestamps must be UTC or include an offset. Use the actual quote timestamp.
Each run evaluates the allowlisted US equities. BUY targets the configured
whole-share position, SELL reduces existing long holdings by up to that
quantity, and HOLD leaves the position alone. The bot skips closed sessions,
stale quotes, and symbols with open orders. Alpaca controls the actual fills.

Preview the next cycle, then add --submit to enable automatic paper orders:

```powershell
python main.py broker-run --model strategy.json --input current.csv --allow-symbol AAPL --quantity 2
python main.py broker-run --model strategy.json --input current.csv --allow-symbol AAPL --quantity 2 --submit --output broker-report.json
python main.py broker-sync
python -m streamlit run dashboard.py -- alpaca-orders.sqlite3
```

Repeat --allow-symbol for additional symbols. Use --broker-db to select a
different order ledger. To operate continuously, invoke broker-run with
--submit from a scheduler after your data feed refreshes current.csv. Each
cycle reconciles outstanding orders before evaluating signals. Run broker-sync
on its own to poll fills without evaluating or submitting orders, including
outside the trading session. Refresh the dashboard to read the updated ledger.

The ledger displays cumulative filled shares and average execution price for
each order, including partial fills. If a request fails and Alpaca cannot find
the client ID, the intent stays marked submission_unknown and blocks further
automatic orders for the symbol. Check the ID in Alpaca before resolving the
uncertain order. Retain the ledger when restarting the bot.

## Schedule the paper bot on Windows

Put the Alpaca paper key ID, Alpaca paper secret, and OpenAI API key in the
repo's ignored .env file as APCA_API_KEY_ID, APCA_API_SECRET_KEY, and OPENAI_API_KEY.
Supply a trained model and an explicit stock allowlist and share target. Train
with the same feature conventions used here: the latest bid/ask midpoint and
mean sentiment of the five newest Alpaca stories per symbol from the last 24
hours. Symbols without stories get a neutral score. Quotes older than five
minutes are skipped. The default quote feed is IEX.

```powershell
python scheduled_paper.py --model strategy.json --symbols AAPL --quantity 1 --check
.\scripts\install-paper-schedule.ps1 -Model strategy.json -Symbols AAPL -Quantity 1 -Submit
python -m streamlit run dashboard.py -- runtime/alpaca-orders.sqlite3
```

The example chooses AAPL and one share. Replace these with your own settings.
The installer checks account and data access before registering a task. Omit
-Submit for a recurring preview. The task runs every five minutes by default
while this Windows user is signed in and the machine is available. It reconciles
outstanding orders even when the market is closed. The task writes its report
and cycle log to the ignored runtime directory. To remove the task, use
Unregister-ScheduledTask -TaskName Agentic-AI-Trading-Bot-Paper.

### Train the AAPL model from Alpaca history

```powershell
python train_alpaca.py --symbol AAPL
python scheduled_paper.py --model runtime/aapl-xgb.json --symbols AAPL --quantity 1 --check
.\scripts\install-paper-schedule.ps1 -Model runtime/aapl-xgb.json -Symbols AAPL -Quantity 1 -Submit
```

Training pulls 60 days of split-adjusted hourly bars and historical news using
the configured paper credentials. It scores up to five stories available by
each bar's closing time and caches repeated summaries for that run. The label
is the following hour's return, with a neutral band of ±0.2%. A chronological
split keeps labels that reach the validation period out of training. Training
uses hourly closes as a proxy for the quote midpoint observed by the scheduled
runner. The hourly validation score does not measure execution performance at
the scheduler's five-minute cadence. Training writes its dataset and model to
the ignored runtime directory.

For local sentiment scoring without OpenAI credits, train with
`--sentiment vader` and pass `-Sentiment vader` to the Windows installer.
For a manual scheduled preflight use `--sentiment vader`. The model records
its training provider so the runner can reject mismatched inputs.

### Compare an AAPL challenger

Run `python compare_aapl.py` after training. It selects XGBoost settings using
four expanding training folds before the incumbent's validation cutoff. The
same held-out quotes are then replayed for both models with one share maximum,
a 1,000 starting balance, and 10 bps adverse execution cost per fill. Signals
fill at the next observed price. An overnight gap can separate observations.
The report marks open positions at the last price.

On the December 10, 2026 comparison, the 62-row holdout showed 41.9% accuracy,
0.347 macro F1, and +0.407% simulated return for the candidate. The incumbent
scored 30.6%, 0.288, and -0.311%, respectively. This is one short hourly
holdout. Returns do not measure the scheduled five-minute execution results.
The candidate is written to the ignored runtime folder without replacing the
incumbent model.

### Public AAPL research signal log

GitHub Pages reads the latest successful historical-data evaluation from the
public-signals branch. To activate the daily workflow, create a verified
[HF Data Library API key](https://hfdatalibrary.com/pages/api), then add it in
the GitHub environment named HF_DATA_API_KEY as an environment secret with the same name.
Run **Public AAPL signals** once manually to check the setup. The workflow
publishes a timestamp and a 20-session educational signal log. It uses a
±0.5% threshold against the prior five-session average and does not place
orders. The source key expires after 30 days. Rotate it before expiry.
