/* Mortgage portfolio credit-risk simulator.
   1. Build a book of N borrowers similar to the Customer page profile, originated over the
      last five years at the market rates and borough prices of their origination month.
   2. Simulate P macro paths for H months: Bank Rate (Vasicek, calibrated), London house prices
      (log-normal, calibrated, borough beta + idiosyncratic noise), and recession arrivals (Poisson)
      that raise default hazards. Scenarios add deterministic shocks.
   3. Each loan refixes at the end of its fixed period at Bank Rate + the spread for its LTV band,
      so rate shocks pass into payments. Monthly default hazard rises with debt-service-to-income
      (DSTI) and LTV; losses depend on the house price at default.
   Expected outcomes are computed per path (conditional on the macro path), so the spread across
   paths is systematic risk, the risk that capital is held against. */
const CreditRisk = (() => {
  function rng(seed) {
    let a = seed >>> 0;
    const u = () => { a |= 0; a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
    const n = () => { let x = 0; while (x === 0) x = u(); return Math.sqrt(-2 * Math.log(x)) * Math.cos(2 * Math.PI * u()); };
    return { u, n };
  }

  const SCENARIOS = {
    base: { label: "Base: calibrated history", rate: () => 0, hpi: () => 0, recession: false },
    rates: { label: "Rate shock: Bank Rate +3pp over a year", rate: (t) => 0.03 * Math.min(1, t / 12) * (t > 36 ? Math.max(0, 1 - (t - 36) / 24) : 1), hpi: (t) => (t < 24 ? Math.log(0.92) / 24 : 0), recession: false },
    crash: { label: "House-price crash: -25% over two years", rate: () => 0, hpi: (t) => (t < 24 ? Math.log(0.75) / 24 : 0), recession: false },
    severe: { label: "Severe stress: crash, rate shock and recession", rate: (t) => 0.025 * Math.min(1, t / 9) * (t > 30 ? Math.max(0, 1 - (t - 30) / 24) : 1), hpi: (t) => (t < 27 ? Math.log(0.68) / 27 : 0), recession: true },
  };

  const MIX = { conservative: [[0.5, 0.6, 0.75], [0.4, 0.75, 0.85], [0.1, 0.85, 0.9]],
    typical: [[0.4, 0.6, 0.75], [0.4, 0.75, 0.9], [0.2, 0.9, 0.95]],
    high: [[0.2, 0.6, 0.75], [0.4, 0.75, 0.9], [0.4, 0.9, 0.95]] };

  function annuity(bal, r, n) { if (n <= 0) return bal; const m = r / 12; return m === 0 ? bal / n : bal * m / (1 - (1 + m) ** -n); }

  function buildBook(o) {
    const R = rng(o.seed);
    const { areas, series, rates, N, income, mix } = o;
    const w = areas.map((a) => a.sales_12m || 1), wsum = w.reduce((s, x) => s + x, 0);
    const pick = () => { let x = R.u() * wsum; for (let i = 0; i < areas.length; i++) { x -= w[i]; if (x <= 0) return i; } return areas.length - 1; };
    const rIdx = Object.fromEntries(rates.dates.map((d, i) => [d, i]));
    const fixAt = (date, ltv) => { const i = rIdx[date] ?? rates.dates.length - 1; const v = (ltv <= 0.75 ? rates.IUMBV34 : rates.IUMB482)[i]; return (v ?? rates.IUMBV34.filter((x) => x != null).at(-1)) / 100; };
    const loans = [];
    for (let k = 0; k < N; k++) {
      const bi = pick(), a = areas[bi], s = series[a.borough];
      const age = Math.floor(R.u() * 60);                     // months since origination
      const oi = Math.max(0, s.dates.length - 1 - age);
      const nowVal = (R.u() < 0.6 ? a.flat_price : a.price) * Math.exp(0.25 * R.n() - 0.03);
      const origVal = nowVal * s.price[oi] / s.price.at(-1);
      let x = R.u(), band = MIX[mix].find(([p]) => (x -= p) <= 0) || MIX[mix][2];
      const ltv0 = band[1] + R.u() * (band[2] - band[1]);
      const loan0 = ltv0 * origVal;
      let inc = income * Math.exp(0.3 * R.n() - 0.045);
      inc = Math.max(inc, loan0 / 4.5);                      // underwriting: at most 4.5x income
      const term = 25 + Math.floor(R.u() * 11);
      const fixLen = R.u() < 0.6 ? 24 : 60;
      // walk the loan from origination to today, refixing at historical market rates
      let bal = loan0, n = term * 12, rate = fixAt(s.dates[oi], ltv0), pmt = annuity(bal, rate, n);
      for (let m = 1; m <= age; m++) {
        bal = bal * (1 + rate / 12) - pmt; n--;
        if (m % fixLen === 0) { const d = s.dates[Math.min(s.dates.length - 1, oi + m)]; rate = fixAt(d, bal / (nowVal * s.price[oi + m] / s.price.at(-1))); pmt = annuity(bal, rate, n); }
      }
      loans.push({ bi, borough: a.borough, income: inc * Math.pow(1.03, age / 12), value: nowVal, bal, n, rate, pmt,
        fixLeft: fixLen - (age % fixLen), fixLen, ltv0, origYear: +s.dates[oi].slice(0, 4) });
    }
    return loans;
  }

  function netMonthly(gross) { return Afford.takeHome(gross, 0.05, "none").net / 12; }

  function simulate(o) {
    const { loans, params: P, scenario, paths, H, seed } = o;
    const R = rng(seed + 99), sc = SCENARIOS[scenario];
    const r = P.rates, nb = o.areas.length;
    const betas = o.areas.map((a) => P.boroughs[a.borough] || { beta: 1, idio_sigma: 0.03 });
    const L = loans.length;
    const lossPaths = new Float64Array(paths), defPaths = new Float64Array(paths);
    const cumDef = Array.from({ length: H }, () => new Float64Array(paths));
    const bankPaths = Array.from({ length: H }, () => new Float64Array(paths));
    const hpiPaths = Array.from({ length: H }, () => new Float64Array(paths));
    const loanPD = new Float64Array(L), loanEL = new Float64Array(L);
    const ead0 = loans.reduce((s, l) => s + l.bal, 0);
    const shockPct = [];
    const h0 = P.basePD / 12;
    for (let p = 0; p < paths; p++) {
      let bank = r.bank_rate, logL = 0, recessionLeft = sc.recession ? 18 : 0, dSum = 0, lSum = 0;
      const logB = new Float64Array(nb);
      const S = new Float64Array(L).fill(1), bal = new Float64Array(L), pmt = new Float64Array(L), rate = new Float64Array(L), n = new Int32Array(L), fixLeft = new Int32Array(L), inc = new Float64Array(L);
      for (let i = 0; i < L; i++) { const l = loans[i]; bal[i] = l.bal; pmt[i] = l.pmt; rate[i] = l.rate; n[i] = l.n; fixLeft[i] = l.fixLeft; inc[i] = netMonthly(l.income); }
      for (let t = 0; t < H; t++) {
        // macro step
        const base = bank - (t > 0 ? sc.rate(t - 1) : 0);
        const next = base + r.vasicek_a * (P.rateTarget - base) / 12 + r.vasicek_sigma * Math.sqrt(1 / 12) * R.n();
        bank = Math.max(0, next) + sc.rate(t);
        if (recessionLeft === 0 && R.u() < P.recessionRate / 12) recessionLeft = 18;
        const inRec = recessionLeft > 0; if (recessionLeft > 0) recessionLeft--;
        const dL = (P.hpiDrift - (inRec ? 0.06 : 0)) / 12 + P.hpiSigma / Math.sqrt(12) * R.n() + sc.hpi(t);
        logL += dL;
        for (let b = 0; b < nb; b++) logB[b] += betas[b].beta * dL + betas[b].idio_sigma / Math.sqrt(12) * R.n();
        bankPaths[t][p] = bank; hpiPaths[t][p] = Math.exp(logL);
        const macro = inRec ? P.recessionMult : 1;
        for (let i = 0; i < L; i++) {
          if (S[i] < 1e-9 || bal[i] <= 0) continue;
          const l = loans[i], val = l.value * Math.exp(logB[l.bi]);
          if (--fixLeft[i] <= 0) {                     // refix: new rate from Bank Rate + LTV-band spread
            const ltv = bal[i] / val;
            const spread = ltv <= 0.75 ? r.spread_2y75 : ltv <= 0.9 ? r.spread_2y90 : ltv <= 0.95 ? r.spread_2y90 + 0.008 : r.spread_svr;
            const old = pmt[i];
            rate[i] = bank + spread; pmt[i] = annuity(bal[i], rate[i], n[i]); fixLeft[i] = l.fixLen;
            if (p === 0 && t < 24) shockPct.push(pmt[i] / old - 1);
            S[i] *= 1 - (ltv < 0.9 ? P.refixAttrition : P.refixAttrition * 0.2);   // leaves at refix (refinances elsewhere)
          }
          if (t % 12 === 11) inc[i] *= 1 + P.incomeGrowth;
          const dsti = pmt[i] / inc[i], ltv = bal[i] / val;
          let h = h0 * Math.exp(P.bDsti * (dsti - 0.3) / 0.1) * Math.exp(P.bLtv * Math.max(0, ltv - 0.9) / 0.1) * macro;
          if (h > 0.2) h = 0.2;
          const d = S[i] * h;
          const lgd = Math.max(0, bal[i] - val * (1 - P.forcedSale - P.saleCosts)) * (1 - P.cure);
          dSum += d * bal[i]; lSum += d * lgd; loanPD[i] += d / paths; loanEL[i] += d * lgd / paths;
          S[i] -= d; S[i] *= 1 - P.monthlyAttrition;
          bal[i] = bal[i] * (1 + rate[i] / 12) - pmt[i]; n[i]--;
        }
        cumDef[t][p] = dSum / ead0;
      }
      lossPaths[p] = lSum; defPaths[p] = dSum / ead0;
    }
    return { lossPaths, defPaths, cumDef, bankPaths, hpiPaths, loanPD, loanEL, ead0, shockPct };
  }

  const quantile = (arr, q) => { const s = Float64Array.from(arr).sort(); const i = (s.length - 1) * q, lo = Math.floor(i); return s[lo] + (s[Math.min(lo + 1, s.length - 1)] - s[lo]) * (i - lo); };
  const mean = (arr) => arr.reduce((s, x) => s + x, 0) / arr.length;

  return { SCENARIOS, buildBook, simulate, quantile, mean };
})();
