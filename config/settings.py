"""
config/settings.py
Single source of truth for Nexus Core.
Secrets come ONLY from environment / .env - never hardcode credentials here.

v3: the system runs on 1-HOUR bars. Five-symbol honest backtests proved
5-minute similar-state recall has no edge after costs (PF 0.41-0.74 on
AAPL/TSLA/NVDA/MSFT/GOOGL) - losses came from noise-churning, not risk
management. Hourly bars cut trade frequency ~12x, shrink costs relative
to moves, and make recalled states actually comparable.

PR2: symbol universe (DB-backed, Alpaca-verified), daily top-N selection,
crypto support.

v3.1: UNIVERSE_POOL - the full candidate watchlist seeded into the DB
(python -m src.universe.seed_universe). Edge is symbol-specific and
time-specific, so the system watches a wide pool and lets the quality
gate decide what actually trades. The data/memory pipeline scripts are
DB-driven (every symbol in the DB gets backfilled, resampled, encoded),
so `symbols` below is now only the offline fallback.

v3.3: daily self-maintenance - the live trader launches the data pump +
Qdrant outcome sync once a day in the background (src/maintenance.py),
so memory outcomes can never silently go stale again.
"""
import os
from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()


class DatabaseSettings(BaseModel):
    url: str = os.getenv("DATABASE_URL", "postgresql://localhost:5432/nexus_core")


class QdrantSettings(BaseModel):
    host: str = os.getenv("QDRANT_HOST", "localhost")
    port: int = int(os.getenv("QDRANT_PORT", "6333"))


class PolygonSettings(BaseModel):
    api_key: str = os.getenv("POLYGON_API_KEY", "")


class GlobalConfig:
    database = DatabaseSettings()
    qdrant = QdrantSettings()
    polygon = PolygonSettings()

    # ----- Universe -----
    symbols = ["AAPL", "TSLA", "MSFT", "GOOGL", "NVDA"]   # offline fallback only
    BAR_MINUTES = 60                     # v3: 1-hour bars (60) or 5-min (5)
    BAR_SUFFIX = "_1h" if BAR_MINUTES == 60 else ""   # DB table suffix

    # ----- Candidate pool (v3.1) -----
    # Seeded into the DB universe by src/universe/seed_universe.py
    # (each name is Alpaca-verified before activation). In 'manual' mode
    # the trader watches EVERY active symbol and the quality gate decides
    # what trades; in 'auto' mode the DailySelector ranks the pool and
    # trades the top N. Liquid, diverse, all Alpaca-tradable.
    UNIVERSE_POOL = [
        # mega-cap tech / semis
        "AAPL", "MSFT", "GOOGL", "NVDA", "TSLA", "AMZN", "META",
        "AMD", "AVGO", "NFLX", "CRM", "ORCL", "ADBE", "QCOM",
        "INTC", "MU", "PLTR",
        # financials
        "JPM", "BAC", "GS", "V", "MA",
        # energy
        "XOM", "CVX",
        # healthcare
        "UNH", "JNJ", "LLY", "PFE",
        # consumer
        "HD", "MCD", "NKE", "SBUX", "DIS",
        # industrials
        "BA", "CAT",
        # high-beta / crypto proxies
        "COIN", "MSTR",
    ]

    # ----- Universe management (PR2) -----
    UNIVERSE_MODE = os.getenv("UNIVERSE_MODE", "manual")   # 'manual' = watch ALL active symbols | 'auto' = selector top-N daily
    TOP_N_SYMBOLS = 5                    # how many symbols the selector trades per day (auto mode)
    CRYPTO_ENABLED = True
    CRYPTO_SYMBOLS = ["BTC/USD", "ETH/USD", "SOL/USD"]
    SELECTOR_ATR_PCT_MIN = 0.0015        # volatility fit floor for the daily selector
    SELECTOR_ATR_PCT_MAX = 0.030         # volatility fit ceiling

    # ----- Brain (case-based memory) -----
    FORWARD_HORIZON_HOURS = 4            # prediction target: N hours ahead (4 bars on 1h)
    MEMORY_NEIGHBORS = 100               # k nearest states to retrieve
    # Neighbor must be older than the horizon (+1h buffer) so its outcome
    # was fully known at decision time -> kills look-ahead.
    MEMORY_MIN_AGE_MINUTES = (FORWARD_HORIZON_HOURS + 1) * 60
    MIN_NEIGHBOR_SIMILARITY = 0.50       # cosine floor; neighbors below this are ignored
    MIN_NEIGHBOR_AGREEMENT = 0.55        # weighted fraction of neighbors agreeing on direction (0.5 = coin flip)
    REGIME_FILTER_ENABLED = True         # prefer neighbors from the same market regime
    BUY_THRESHOLD = 0.52                 # HOLD zone between 0.48 and 0.52
    SELL_THRESHOLD = 0.48
    PCA_COMPONENTS = 64

    # ----- Sentiment -----
    USE_REAL_SENTIMENT = True            # FinBERT on real headlines (live only)
    SENTIMENT_BIAS = 0.05                # live bias strength
    SENTIMENT_IN_BACKTEST = False        # keep bias OFF in backtests (honesty)

    # ----- Entry quality gate -----
    ENTRY_CONVICTION_MARGIN = 0.015      # min |prob - 0.5|
    # v3.7.0: RECALIBRATED to the FIXED quality formula (see meta_learner v2.3.0).
    # Old scale: conviction saturated at 1.0 for |wmean| >= 0.004, so ~20% of all
    # readings pinned q in a flat 0.43-0.47 plateau and every gate below was
    # decided by saturation, not merit. New scale measured on 52,373 live
    # readings (Sep 15 - Oct 13 2026), quality computed from PRE-nudge prob:
    # stock BUY/SELL signals run p50=0.068 with a strong-evidence plateau at
    # 0.149-0.165 (top ~35%); crypto runs a smooth gradient p50=0.015, p85=0.029.
    MIN_SIGNAL_QUALITY = 0.07            # stock floor: passes the top ~43% (was 0.35 on the broken scale)
    QUALITY_MEMORY_REF_N = 80            # v3.6: quality is scaled by min(1, n/this) - thin memories can't enter

    # ----- Signal-strength position sizing (quality tiers) -----
    # v3.7.0: recalibrated to the fixed quality scale (meta_learner v2.3.0),
    # measured on 52,373 live readings. STRONG = the strong-evidence plateau
    # (q >= 0.156, top ~23% of stock signals - wmean ~0.7%/4h with ~3:1
    # neighbor agreement); MEDIUM = the upper band of the normal population.
    QUALITY_STRONG = 0.156               # strong-evidence plateau floor
    QUALITY_MEDIUM = 0.10                # upper normal band
    # v3.7.12 SCALE-UP PHASE 1 (2x): risk per trade doubled in every tier.
    # GATED: 2 weeks of realized-PnL verification (v3.7.11 fill-based
    # accounting) before any further increase. Do NOT raise above 2x
    # without that evidence - size scales losses exactly as much as wins.
    RISK_PCT_STRONG = 0.040              # 4.0% of slice risked on strong signals (2x)
    RISK_PCT_MEDIUM = 0.020              # 2.0% (2x)
    RISK_PCT_WEAK = 0.010                # 1.0% (2x)
    NOTIONAL_CAP_PCT = 0.75              # max notional per position, % of per-symbol capital
    NOTIONAL_CAP_ABS = 75000             # absolute $ cap per position

    # ----- v3.6: entry analysis gates -----
    # Evidence (Aug 27 - Sep 2 week): every loser came from the same cluster -
    # BUY in regime=trend_down with fearful sentiment on a thin (n=35) memory.
    # These gates make the brain prove the setup before money moves.
    # v3.6.7: memory depth is a FLOOR, not a scaler. Measured live Sep 2026:
    # stocks sit at n=35, so eff_q = q x (n/80) made even the 0.35 floor
    # unreachable (needed q >= 0.80; max q ever observed = 0.48) - a total
    # entry lockout, 10 days 0 trades. The backtest always runs n=100
    # (eff = raw q), so gating on RAW q also restores live<->backtest parity.
    # Below MIN_MEMORY_NEIGHBORS there is no evidence base at all -> no trade.
    MIN_MEMORY_NEIGHBORS = 20

    # v3.6.6: recalibrated to the MEASURED live feed distribution (same lesson as
    # the 0.60 quality dead-gate). NewsAPI keyword search returns mostly macro
    # doom headlines that merely mention the ticker, so this feed lives at
    # -0.75..-1.00 during any gloomy macro week. Measured Sep 8-11 2026: 40% of
    # ALL stock readings were <= -0.60 -> the old veto was a permanent lockout
    # (0 trades in 6 days; 1,739 high-q signals killed). New thresholds keep the
    # true panic tail (~9% of readings) while letting normal bad-news weeks trade.
    # v3.6.7: these are now STRENGTH ESCALATORS, not lockouts - the NewsAPI
    # keyword feed saturates at exactly -1.00 during any gloomy macro week
    # (measured: 9% of ALL stock readings pinned at <= -0.90 even after the
    # v3.6.6 recalibration). Bad news no longer forbids entries; it demands
    # QUALITY_STRONG. Sizing already scales down with quality.
    SENTIMENT_VETO_LONG = -0.90          # sent <= this -> LONG needs QUALITY_STRONG
    SENTIMENT_VETO_SHORT = 0.90          # sent >= this -> SHORT needs QUALITY_STRONG
    TOXIC_REGIME_SENT = -0.75            # trend_down AND sent <= this -> LONG needs QUALITY_STRONG
    # v3.7.0: recalibrated to the fixed quality scale (= QUALITY_STRONG).
    TREND_REGIME_MIN_QUALITY = 0.156     # LONG in trend_down (SHORT in trend_up) must be STRONG-tier
    CRYPTO_MOMENTUM_GATE = True          # crypto LONG needs price > sma200 AND 24h return > 0
    # v3.7.0: recalibrated to the fixed quality scale. Crypto keeps its own
    # floor - its q is a smooth gradient (no plateau) and structurally lower,
    # so 0.029 = p85 of crypto signals: selective. The momentum gate + bar
    # confirmations below do the protective work.
    CRYPTO_MIN_SIGNAL_QUALITY = 0.029    # quality floor for crypto entries (stocks use MIN_SIGNAL_QUALITY)
    SESSION_OPEN_NO_ENTRY_MINUTES = 60   # no stock entries in the first 60 min of the US session
    ORDER_FILL_TIMEOUT_SECONDS = 90      # was 30s - 4 orders died unfilled at the volatile open

    # ----- v3.6.3: entry confirmation (the "analyse the bars before entering" layer) -----
    # The brain votes from memory; these make the CURRENT tape agree before
    # money moves. Each is independently switchable.
    ENTRY_BAR_CONFIRM_ENABLED = True     # last closed bar must move WITH the signal (LONG: ret_1 > 0)
    # v3.6.4: measured over 6 symbols x 3 months - strict sign-agreement blocked
    # 77% of otherwise-valid entries (747 of 970) because the brain often buys
    # dips / sells rips, so the last bar is frequently AGAINST the signal.
    # Tolerance: only block when the last bar moves STRONGLY against the signal
    # (more than this many x ATR). 0.5 = block only real counter-bars; 0 = strict.
    ENTRY_BAR_CONFIRM_TOLERANCE_ATR = 0.5
    ENTRY_VWAP_CONFIRM_ENABLED = True    # LONG only above today's VWAP, SHORT only below (buyers/sellers in control)
    # v3.6.5: measured after the bar-confirm fix - strict VWAP side-agreement
    # became the #1 blocker (401 of 777 blocks, 52%). The brain buys dips, and
    # dips often sit slightly BELOW VWAP. Tolerance: only block when price is
    # DEEPLY on the wrong side of VWAP (more than this many ATR). 0 = strict.
    ENTRY_VWAP_CONFIRM_TOLERANCE_ATR = 0.5
    ENTRY_NO_CHASE_ENABLED = True        # skip if the last bar spiked > NO_CHASE_MAX_RANGE_ATR x ATR (never chase)
    ENTRY_NO_CHASE_MAX_RANGE_ATR = 1.5
    ENTRY_ADX_MIN = 20.0                 # with-trend entries need a real trend (ADX >= this; 0 = off)

    # ----- v3.6: loss cooldowns (the ETH 3-stops-in-7h fix) -----
    COOLDOWN_AFTER_CLOSE_BARS = 3        # was 1 (5 min) - ETH re-entered 10 min after a stop
    LOSS_COOLDOWN_HOURS = 24             # after a STOP_LOSS, symbol is banned this long
    REPEAT_LOSS_WINDOW_DAYS = 7          # 2 stop-outs inside this window ...
    REPEAT_LOSS_COOLDOWN_HOURS = 72      # ... bans the symbol this long

    # ----- Trade structure (1h recalibration) -----
    # 1h ATR is ~3-4x the 5-min ATR, so stops get tighter in ATR units:
    # SL 2xATR, TP 3xATR (R:R 1.5), breakeven at 1.5xATR.
    STOP_ATR_MULT = 2.0                  # stop distance = 2 x ATR(1h)
    REWARD_RISK_RATIO = 1.5              # TP = 1.5R (3 x ATR)
    BREAKEVEN_ATR_MULTIPLE = 1.5         # move stop to entry after 1.5 x ATR profit
    SLIPPAGE_BPS = 0.0005
    COMMISSION_BPS = 0.0003
    TIME_LIMIT_BARS = 16                 # v3.6: was 8 - TP needs 3 ATR, unreachable in 8h on crypto
    COOLDOWN_BARS = 3                  # v3.6: was 1 (see COOLDOWN_AFTER_CLOSE_BARS)

    # ----- SMA exit (DISABLED) -----
    # Structurally guaranteed-loss exit (entries require price beyond the
    # 200 SMA; exits fired beyond it in the losing direction).
    SMA_EXIT_ENABLED = False
    SMA_EXIT_BUFFER_ATR = 0.25
    SMA_EXIT_CONFIRM_BARS = 2

    # ----- Daily guards -----
    DAILY_LOSS_LIMIT_PCT = 0.05          # stop trading the symbol day after -5%
    DAILY_PROFIT_TARGET_PCT = 0.02       # +2% day -> stop opening new trades (0 = disabled)
    DAILY_TARGET_LOCK_BREAKEVEN = True   # when target hit, move open stops to breakeven

    # ----- Profit locking (v3.6 rebuild) -----
    # The old stack armed the retracement lock at +0.7 ATR and exited at +0.5
    # ATR: winners were cut to ~+$28 crumbs (median hold 1.6h) while losers
    # ran the full -2 ATR stop. Breakeven/trailing NEVER fired all week.
    # New stack: scale out, ratchet real profit, trail wide, lock 60% of peak.
    ENABLE_PARTIAL_TAKE_PROFIT = False   # replaced by SCALE_OUT below
    PARTIAL_TP_THRESHOLD = 0.60
    PARTIAL_CLOSE_PCT = 0.50
    ENABLE_TRAILING_TP = False           # replaced by the v3.6 trailing stop
    TRAILING_TP_ATR_TRIGGER = 3.0
    TRAILING_TP_DISTANCE_ATR = 1.5
    ENABLE_PROFIT_DRAWDOWN_PROTECTION = True
    RETRACEMENT_ARM_ATR = 2.0            # v3.7.2: restored - +1.25 strangled winners (AAPL +863 -> +8)
    RETRACEMENT_KEEP_PCT = 0.60          # exit if profit falls to 60% of peak
    PROFIT_RATCHET_ATR = 1.5             # v3.7.2: restored - at +1.5 ATR the stop ratchets up ...
    RATCHET_LOCK_ATR = 0.50              # ... to entry + 0.5 ATR (locks real money, not breakeven)
    # v3.6.8: early harvest rung, measured on live MFE (Sep 2026): stock entries
    # typically peak +0.3..+0.8 ATR intraday - CVX peaked +0.80, XOM +0.31, both
    # BELOW every profit mechanism (first rung was +1.0) and decayed to full
    # -2 ATR stop-outs (-$588 combined). Once +0.75 ATR, the stop moves to
    # entry + 0.10 ATR: "started in profit" can no longer become "full loss".
    # v3.7.1 (user mandate): lock FASTER - arm moved inside the MFE band.
    # v3.7.2 (measured): 0.45/+0.10 was INSIDE the noise - armed trades died on
    # normal 0.35-ATR pullbacks (AAPL +863 -> +8). 0.60/+0.15 still catches the
    # NVDA/TSLA fade pattern but lets breathing winners live.
    BREAKEVEN_LOCK_ENABLED = True
    BREAKEVEN_LOCK_ARM_ATR = 0.60        # arm the early lock at +0.60 ATR (v3.7.0: 0.75, v3.7.1: 0.45)
    BREAKEVEN_LOCK_PLUS_ATR = 0.15       # stop -> entry + 0.15 ATR (real lock, survives noise)
    # v3.6.9: overnight gap protection (stocks only). Measured live Sep 2026:
    # CVX/XOM/NVDA all entered fine, faded slowly, then died OVERNIGHT while no
    # exit could execute (-$588 and -$433). Crypto (24/7) has no such trap -
    # every crypto trade closed +$46/-$1. Rule: in the last EOD_FLATTEN_MINUTES
    # of the session, a stock position that can still lose is closed at market.
    # Early-locked trades (stop >= entry, "cannot lose") are free to hold.
    EOD_FLATTEN_ENABLED = True
    EOD_FLATTEN_MINUTES = 30
    # v3.7.0 (user mandate): stocks are INTRADAY-ONLY - every non-crypto
    # position closes before the bell, winners included. No overnight exposure.
    EOD_FLATTEN_ALL_STOCKS = True
    # v3.7.0: a stock trade opened this late can't breathe before the flatten
    STOCK_ENTRY_CUTOFF_MINUTES = 60

    # v3.7.0 (user mandate): daily guardrails in USD. Hit either rail ->
    # no new entries for the rest of the day (existing positions still managed).
    # v3.7.3: rails measure TOTAL day P&L (realized + open positions), and on
    # the profit target all open winners lock at breakeven+ so the banked day
    # cannot bleed back. Target lowered 200 -> 100 (user: "no greedy") -
    # measured live week Oct 19-21: best intraday gain was ~+$140, so $100
    # actually fires on good days instead of never.
    # v3.7.12 PHASE 1 rails: target 2x ($200). Loss limit is $400 by user
    # decision (NOT 2x) - at 2x size one full stop-out ~= the daily limit,
    # so one genuinely bad trade ends the day. Tighter on purpose.
    DAILY_PROFIT_TARGET_USD = 200.0
    DAILY_LOSS_LIMIT_USD = 400.0

    # v3.7.4 (user mandate: stop the bleed, small green days over big swings):
    # 1) Correlation clusters - one open position per cluster. GS+JPM and V+MA
    #    doubled the SAME bet three times in the Oct 27-30 week (~-$600).
    CORRELATION_CLUSTERS = {
        'payments': ['V', 'MA'],
        'banks': ['GS', 'JPM', 'BAC'],
        'semis': ['NVDA', 'AMD', 'MU', 'AVGO', 'INTC'],
        'mega_tech': ['AAPL', 'MSFT', 'GOOGL', 'AMZN', 'META', 'NFLX'],
        'energy': ['XOM', 'CVX'],
        'crypto_beta': ['BTC/USD', 'ETH/USD', 'SOL/USD', 'MSTR', 'COIN'],
    }
    MAX_OPEN_PER_CLUSTER = 1
    # 2) Fighting the regime needs real neighbor agreement, not a coin flip -
    #    every Oct 27-30 loser was a counter-regime BUY at agree ~0.50.
    COUNTER_REGIME_MIN_AGREEMENT = 0.55
    # 3) Crypto entries need a minimum of agreement too (Oct 21 ETH/BTC stops
    #    entered on agree +0.22/+0.18 = 4:1 evidence AGAINST the trade).
    CRYPTO_MIN_AGREEMENT = 0.35
    # 4) When the daily loss rail trips, open positions go on a tight leash
    #    instead of keeping the full -2 ATR stop (Oct 30: -303 rail, -663 close).
    LOSS_RAIL_LEASH_ATR = 0.75
    # 5) Watchdog: exit for supervisor restart if no cycle completes (silent
    #    network hangs froze the trader Oct 27 and Oct 30).
    WATCHDOG_STALE_SECONDS = 900

    # v3.7.0 (user mandate): signal-strength sizing. Risk scales from 1.0x at
    # the entry floor (MIN_SIGNAL_QUALITY) to SIZE_BY_QUALITY_MAX_MULT at
    # QUALITY_STRONG. Hard notional/buying-power caps still apply after.
    SIZE_BY_QUALITY_ENABLED = True
    SIZE_BY_QUALITY_MAX_MULT = 1.5

    # v3.7.0: exhaustion filter (RSI + MACD histogram) - never buy a momentum
    # top or sell a momentum bottom. Defensive: missing indicator data never
    # blocks (activates once the indicator set provides rsi_14 / macd_hist).
    EXHAUSTION_FILTER_ENABLED = True
    EXHAUSTION_RSI_LONG = 70.0
    EXHAUSTION_RSI_SHORT = 30.0
    TRAILING_STOP_ACTIVATE_ATR = 2.0     # v3.7.2: compromise (v3.7.0: 2.5, v3.7.1: 1.5)
    TRAILING_STOP_DISTANCE_ATR = 1.5     # trail 1.5 ATR behind the peak (tighter than v3.7.0's 2.5)
    SCALE_OUT_ENABLED = True             # sell 1/3 at +0.60 ATR and 1/3 at +1.75 ATR, trail the rest
    SCALE_OUT_1_ATR = 0.60               # v3.7.2: compromise (v3.7.0: 0.75, v3.7.1: 0.50)
    SCALE_OUT_2_ATR = 1.75               # v3.7.2: compromise (v3.7.0: 2.0, v3.7.1: 1.25)
    SCALE_OUT_PCT = 0.33
    # In-trade re-analysis: the brain re-judges every open position each cycle
    FLIP_EXIT_PROFIT_ATR = 0.5           # brain flips against + profit >= 0.5 ATR -> exit NOW (no 2-flip wait)
    FLIP_TIGHTEN_UNDERWATER = True       # brain flips against while underwater -> tighten stop to 1 ATR

    # ----- Live observability (v3.6.2) -----
    POSITION_HEARTBEAT_BARS = 4          # Telegram position status card every N bars per open trade
    TRAIL_ALERT_STEP_ATR = 0.25          # alert each time the trailing stop ratchets by >= this many ATR
    ENABLE_TIME_PARTIAL = True
    TIME_PARTIAL_BARS = 12
    TIME_PARTIAL_PROFIT_ATR = 0.5

    # ----- Data freshness -----
    MAX_DATA_AGE_SECONDS = 600           # refuse to trade on bars older than 10 min
    DATA_FETCH_TIMEOUT = 30

    # ----- Daily self-maintenance (v3.3) -----
    # The live trader runs `python -m src.maintenance` (data pump + Qdrant
    # outcome sync) once a day in the background. Trading never pauses.
    DAILY_MAINTENANCE_ENABLED = True     # set False to go back to manual runs
    DAILY_MAINTENANCE_UTC_HOUR = 7       # 07:00 UTC = 08:00 WAT - after US close, before next open
    MAINTENANCE_SYNC_DAYS = 10           # incremental outcome sync window (self-heals gaps <= 10 days)
    MAINTENANCE_TIMEOUT_SECONDS = 3600   # per-job timeout (pump / sync)

    # ----- Position adoption & honest sizing (v3.4) -----
    # The trader reconciles with the broker at startup AND every cycle:
    # positions opened before a restart (or manually at the broker) are
    # ADOPTED and managed with the exact same exit rules as new trades -
    # never closed blindly. Sizing uses the REAL account equity instead of
    # a fixed fictional slice, and every entry is capped by live buying power.
    ADOPT_BROKER_POSITIONS = True        # watch/manage positions that already exist at Alpaca
    ADOPTED_TIME_LIMIT_ENABLED = True    # adopted positions obey the same 8h time limit (False = exempt them)
    USE_REAL_ACCOUNT_SIZING = True       # slice = equity x SLICE_PCT_OF_EQUITY (still capped at $100k)
    SLICE_PCT_OF_EQUITY = 0.33           # ~ equity / MAX_POSITIONS -> no leverage by construction
    BUYING_POWER_USAGE_CAP = 0.95        # one entry may use at most 95% of live buying power

    # ----- Circuit breakers -----
    MAX_DRAWDOWN_PCT = 0.10
    VOLATILITY_FILTER_ENABLED = True
    MIN_ATR_THRESHOLD = 0.5
    VOLATILITY_RATIO_MAX = 3.0

    # ----- Notifications -----
    TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
    TELEGRAM_EOD_REPORT = True           # end-of-day analysis report
    TELEGRAM_HEARTBEAT_CYCLES = 6        # equity heartbeat every N cycles (~30 min)

    # ----- v3.7.6: durability + phone alarms -----
    # A REAL stop order rests at Alpaca for every stock position, so
    # protection survives laptop power loss / internet outage / crashes.
    SERVER_SIDE_STOPS_ENABLED = True
    # When the daily profit target trips, market-close every position that is
    # in profit immediately (bank the day). Red positions keep their rules.
    CLOSE_WINNERS_ON_TARGET = True
    # Where the day rails + open-position brackets are persisted so restarts
    # never forget the baseline, the halt flags, or a locked stop.
    STATE_FILE = "data/live_state.json"
    # Phone alarms (keys live in .env, never here):
    #   PUSHOVER_APP_TOKEN / PUSHOVER_USER_KEY  -> ringing critical alerts
    #   HEALTHCHECK_PING_URL                    -> dead-man's switch ping
    PUSHOVER_APP_TOKEN = os.getenv("PUSHOVER_APP_TOKEN", "")
    PUSHOVER_USER_KEY = os.getenv("PUSHOVER_USER_KEY", "")
    HEALTHCHECK_PING_URL = os.getenv("HEALTHCHECK_PING_URL", "")

    # ----- Misc -----
    WIN_RATE_WINDOW = 20
    ENABLE_DYNAMIC_THRESHOLDS = False
    USE_BROKER_BRACKET_ORDERS = False


config = GlobalConfig()
