// The model library shown on the Monitor page: what is live in the lab, what is in the code base, and
// what can be built next on free data. References are to the method's original or standard source.

export type Status = "live" | "code" | "next";

export interface ModelCard {
  id: string;
  family: string;
  name: string;
  status: Status;
  question: string;
  desk: string;
  reading?: string;
  data: string;
  refs: string[];
}

export const FAMILIES = ["Relative value", "Mean reversion", "Regimes & anomalies", "Volatility", "Curve & fundamentals", "Positioning & flow"];

export const MODELS: ModelCard[] = [
  {
    id: "zscore", family: "Relative value", name: "Rolling & seasonal z-score", status: "live",
    question: "How far is the spread from its own recent norm, and from its norm for this time of year?",
    desk: "First screen on every crack and arb. Seasonal z matters most for gasoline and gas, where a 'high' summer crack can be normal.",
    reading: "Watch cards: z 1y and seasonal z markers on the gauge.",
    data: "Front-month closes (Yahoo, free)",
    refs: ["Borovkova & Geman (2006), Seasonal and stochastic effects in commodity forward curves, Rev. Derivatives Research"],
  },
  {
    id: "seasonal", family: "Relative value", name: "5-year seasonal range", status: "live",
    question: "Is this year tracking inside the min/max of the last five years on the same date?",
    desk: "The standard desk chart for cracks, gas storage and calendar spreads. Leaving the band is the signal to look for a fundamental reason.",
    reading: "Detail panel: Seasonal range chart.",
    data: "Front-month closes",
    refs: ["Industry convention (EIA, exchange and broker research); seasonality as in Borovkova & Geman (2006)"],
  },
  {
    id: "ou", family: "Mean reversion", name: "Ornstein-Uhlenbeck fit & s-score", status: "live",
    question: "If the past year's mean reversion persists, where does the spread drift and how fast?",
    desk: "Half-life sizes the holding period of a relative-value trade; the s-score normalises distance by the model's equilibrium dispersion.",
    reading: "Watch cards: half-life and OU 20d; detail: projection cone.",
    data: "Spread history",
    refs: ["Schwartz (1997), The stochastic behavior of commodity prices, J. Finance", "Avellaneda & Lee (2010), Statistical arbitrage in the US equities market, Quantitative Finance"],
  },
  {
    id: "adf", family: "Mean reversion", name: "ADF & Engle-Granger cointegration", status: "live",
    question: "Is the spread stationary, or does it behave like a random walk that only looks mean-reverting?",
    desk: "Guards against fading a spread that has re-based (new refinery capacity, export constraints, pipeline changes).",
    reading: "Watch cards: ADF p (1y). Engle-Granger is in energylab.monitor.stats.",
    data: "Spread / leg history",
    refs: ["Dickey & Fuller (1979), JASA", "Engle & Granger (1987), Co-integration and error correction, Econometrica", "Girma & Paulson (1999), Risk arbitrage opportunities in petroleum futures spreads, J. Futures Markets"],
  },
  {
    id: "vr", family: "Mean reversion", name: "Variance ratio & Hurst exponent", status: "live",
    question: "Do moves tend to reverse (VR < 1, H < 0.5) or to extend (VR > 1, H > 0.5) over two weeks?",
    desk: "Tells you whether to fade or follow a move. Robust to heteroskedasticity, which matters in energy.",
    reading: "Watch cards: VR(10) with p-value, Hurst.",
    data: "Spread history (2y)",
    refs: ["Lo & MacKinlay (1988), Stock market prices do not follow random walks, Rev. Financial Studies", "Hurst (1951), Trans. ASCE"],
  },
  {
    id: "kalman", family: "Mean reversion", name: "Kalman dynamic hedge ratio", status: "live",
    question: "Is the fixed 1:1 (or 3:2:1) ratio still the right hedge, or has the relationship drifted?",
    desk: "A drifting beta means the quoted spread carries outright exposure; the innovation z flags breaks the static spread hides.",
    reading: "Detail panel: Kalman beta and innovation z.",
    data: "Leg prices in USD",
    refs: ["Kalman (1960), J. Basic Engineering", "Elliott, van der Hoek & Malcolm (2005), Pairs trading, Quantitative Finance"],
  },
  {
    id: "gmm", family: "Regimes & anomalies", name: "Gaussian-mixture vol regimes", status: "live",
    question: "Is the market calm, normal or stressed by the standards of the last three years?",
    desk: "Same z-score means different things in calm and stressed regimes; regime-aware thresholds cut false alarms.",
    reading: "Watch cards and vol table: regime. Detail: ML diagnostics history.",
    data: "Daily changes",
    refs: ["McLachlan & Peel (2000), Finite Mixture Models, Wiley"],
  },
  {
    id: "iforest", family: "Regimes & anomalies", name: "Isolation Forest anomaly score", status: "live",
    question: "Does today look unlike the last three years (size of move and vol together)?",
    desk: "Catches bad prints and roll artefacts as well as genuine shocks; check before acting on any z-score.",
    reading: "Watch cards: anomaly (5d max). Detail: ML diagnostics.",
    data: "Daily changes",
    refs: ["Liu, Ting & Zhou (2008), Isolation Forest, IEEE ICDM"],
  },
  {
    id: "markov", family: "Regimes & anomalies", name: "Markov-switching regression", status: "next",
    question: "What is the probability of switching regime, not just the current one?",
    desk: "Gives persistence of regimes (expected duration), which GMM ignores.",
    data: "Daily changes (statsmodels MarkovRegression)",
    refs: ["Hamilton (1989), A new approach to the economic analysis of nonstationary time series, Econometrica"],
  },
  {
    id: "breaks", family: "Regimes & anomalies", name: "Structural breaks (Bai-Perron, CUSUM)", status: "next",
    question: "When did the spread's mean shift, so that older history should be discarded?",
    desk: "Sets the lookback for z-scores after events like the 2015 US export ban repeal or the 2022 European gas crisis.",
    data: "Spread history",
    refs: ["Bai & Perron (1998), Econometrica", "Brown, Durbin & Evans (1975), JRSS B"],
  },
  {
    id: "har", family: "Volatility", name: "HAR-RV volatility forecast", status: "live",
    question: "What realized vol should we expect over the next week, against simple baselines?",
    desk: "Anchor for option pricing when no implied vol is available; compare with your proxy IV to judge rich/cheap optionality.",
    reading: "Vol table: HAR 5d, with QLIKE against RV22 and EWMA.",
    data: "Front-month closes",
    refs: ["Corsi (2009), A simple approximate long-memory model of realized volatility, J. Financial Econometrics"],
  },
  {
    id: "garch", family: "Volatility", name: "GARCH / EGARCH", status: "next",
    question: "How does vol react to shocks, and is the reaction asymmetric (up moves in gas, down moves in crude)?",
    desk: "Term structure of vol forecasts for option tenors; asymmetry informs skew.",
    data: "Front-month closes (arch package)",
    refs: ["Bollerslev (1986), J. Econometrics", "Nelson (1991), Econometrica"],
  },
  {
    id: "ivrv", family: "Volatility", name: "Implied vs realized (variance premium)", status: "next",
    question: "Is option vol rich or cheap against what the market then delivered?",
    desk: "Core of option selling and buying decisions. Needs real implied vols: CVOL/OVX or a paid options feed.",
    data: "OVX (CBOE, free daily) for crude; paid for others",
    refs: ["Carr & Wu (2009), Variance risk premiums, Rev. Financial Studies"],
  },
  {
    id: "storage", family: "Curve & fundamentals", name: "Theory of storage: inventories vs curve", status: "next",
    question: "Does the calendar spread match inventories? Low stocks should mean backwardation.",
    desk: "Regress M1-M2 or M1-M6 on stocks vs 5y average (EIA weekly); residual is the fundamental mispricing.",
    data: "EIA weekly petroleum & gas storage (free API, already in energylab.data.eia)",
    refs: ["Working (1949), The theory of price of storage, AER", "Gorton, Hayashi & Rouwenhorst (2013), The fundamentals of commodity futures returns, Rev. Finance"],
  },
  {
    id: "twofactor", family: "Curve & fundamentals", name: "Schwartz-Smith two-factor curve", status: "next",
    question: "How much of a curve move is short-term (mean-reverting) vs long-term (equilibrium) price?",
    desk: "Separates prompt dislocations from structural repricing; prices calendar spread options consistently.",
    data: "Per-contract curves (Yahoo, in the lab)",
    refs: ["Schwartz & Smith (2000), Short-term variations and long-term dynamics in commodity prices, Management Science", "Gibson & Schwartz (1990), J. Finance"],
  },
  {
    id: "lngarb", family: "Curve & fundamentals", name: "LNG arbitrage band (TTF-HH)", status: "next",
    question: "Is the transatlantic spread above the cost of moving a cargo (liquefaction + shipping + regas)?",
    desk: "TTF-HH below the variable export cost implies US cargo cancellations; far above it means capacity is the constraint.",
    data: "TTF, HH (in the lab) + published cost assumptions",
    refs: ["Industry netback convention; see IEA Gas Market Reports"],
  },
  {
    id: "weather", family: "Curve & fundamentals", name: "Weather (HDD/CDD) model for gas", status: "next",
    question: "How much of the NG move is explained by the weather forecast change?",
    desk: "Degree-day surprises drive prompt gas; a residual vs weather isolates other drivers.",
    data: "NOAA degree days (free)",
    refs: ["Mu (2007), Weather, storage, and natural gas price dynamics, Energy Economics"],
  },
  {
    id: "cot", family: "Positioning & flow", name: "CFTC positioning z-score", status: "next",
    question: "Are managed-money positions stretched, so that a move could be amplified by liquidation?",
    desk: "Extreme net length in crude or gas is a crowding risk input to sizing.",
    data: "CFTC Commitments of Traders (free, already in energylab.data.cftc)",
    refs: ["Büyükşahin & Harris (2011), Do speculators drive crude oil futures prices?, Energy Journal"],
  },
  {
    id: "news", family: "Positioning & flow", name: "News flow & AI event tagging", status: "code",
    question: "Which headlines are moving the spread, and is today's move news-driven or technical?",
    desk: "The AI analyst reads headlines with the numbers; next step is an event-count series per topic (OPEC, outages, weather).",
    reading: "News page and AI analyst tab.",
    data: "RSS + GDELT (free)",
    refs: ["Tetlock (2007), Giving content to investor sentiment, J. Finance"],
  },
];
