/* Affordability engine (England & NI, tax year 2026/27). Illustrative, not advice.
   Shared by the Customer and Bank pages. */
const Afford = (() => {
  const TAX = { pa: 12570, taperFrom: 100000, basicBand: 37700, addFrom: 125140, basic: 0.2, higher: 0.4, add: 0.45 };
  const NI = { pt: 12570, uel: 50270, main: 0.08, upper: 0.02 };
  const SL = { none: null, plan1: { t: 26900, r: 0.09 }, plan2: { t: 29385, r: 0.09 } };

  function takeHome(gross, pensionPct = 0, plan = "none") {
    if (!gross || gross <= 0) return { gross: 0, net: 0, tax: 0, ni: 0, sl: 0, pension: 0 };
    const pension = gross * pensionPct;              // net-pay arrangement: relief at source of tax, not NI
    const income = gross - pension;
    const pa = Math.max(0, TAX.pa - Math.max(0, income - TAX.taperFrom) / 2);
    const taxable = Math.max(0, income - pa);
    const tax = TAX.basic * Math.min(taxable, TAX.basicBand)
      + TAX.higher * Math.max(0, Math.min(taxable, TAX.addFrom) - TAX.basicBand)
      + TAX.add * Math.max(0, taxable - TAX.addFrom);
    const ni = NI.main * Math.max(0, Math.min(gross, NI.uel) - NI.pt) + NI.upper * Math.max(0, gross - NI.uel);
    const s = SL[plan];
    const sl = s ? s.r * Math.max(0, gross - s.t) : 0;
    return { gross, pension, tax, ni, sl, net: gross - pension - tax - ni - sl };
  }

  function sdlt(price, ftb) {
    const slice = (bands) => bands.reduce((acc, [lo, hi, r]) => acc + Math.max(0, Math.min(price, hi) - lo) * r, 0);
    if (ftb && price <= 500000) return slice([[300000, 500000, 0.05]]);
    return slice([[125000, 250000, 0.02], [250000, 925000, 0.05], [925000, 1500000, 0.10], [1500000, Infinity, 0.12]]);
  }

  const payment = (loan, rate, years) => {
    if (loan <= 0) return 0;
    const r = rate / 12, n = years * 12;
    return r === 0 ? loan / n : (loan * r) / (1 - (1 + r) ** -n);
  };
  const loanFromPayment = (pmt, rate, years) => {
    if (pmt <= 0) return 0;
    const r = rate / 12, n = years * 12;
    return r === 0 ? pmt * n : (pmt * (1 - (1 + r) ** -n)) / r;
  };

  /* p: {gross1, gross2, pensionPct, plan1, plan2, deposit, ftb, rate, stressRate, term, lti, buffer, fees, minDepositPct, budget[]} */
  function evaluate(p) {
    const a = takeHome(p.gross1, p.pensionPct, p.plan1), b = takeHome(p.gross2, p.pensionPct, p.plan2);
    const netMonthly = (a.net + b.net) / 12;
    const sum = (kind) => p.budget.filter((r) => r.kind === kind).reduce((s, r) => s + (+r.amount || 0), 0);
    const essentials = sum("essential"), credit = sum("credit"), discretionary = sum("discretionary"), saving = sum("saving");
    const lenderDisposable = Math.max(0, netMonthly - essentials - credit);
    const ltiCap = p.lti * (p.gross1 + (p.gross2 || 0));
    const affCap = loanFromPayment(lenderDisposable * p.buffer, p.stressRate, p.term);
    const maxLoan = Math.max(0, Math.min(ltiCap, affCap));
    const fees = p.fees;
    const feasible = (price) => {
      const dep = p.deposit - fees - sdlt(price, p.ftb);
      return dep >= p.minDepositPct * price && price - dep <= maxLoan;
    };
    let lo = 0, hi = 5e6;
    if (!feasible(1000)) lo = hi = 0;
    else for (let i = 0; i < 50; i++) { const mid = (lo + hi) / 2; feasible(mid) ? (lo = mid) : (hi = mid); }
    const maxPrice = Math.floor(lo / 1000) * 1000;
    return { a, b, netMonthly, essentials, credit, discretionary, saving, lenderDisposable, ltiCap, affCap, maxLoan, maxPrice,
      binding: ltiCap <= affCap ? "income multiple" : "affordability" };
  }

  /* Cost of buying a given price with this profile. */
  function atPrice(p, price, rateFor) {
    const stamp = sdlt(price, p.ftb);
    const dep = Math.max(0, p.deposit - p.fees - stamp);
    const loan = Math.max(0, price - dep);
    const ltv = price > 0 ? loan / price : 0;
    const rate = rateFor ? rateFor(ltv) : p.rate;
    return { price, stamp, dep, loan, ltv, rate, pmt: payment(loan, rate, p.term) };
  }

  return { takeHome, sdlt, payment, loanFromPayment, evaluate, atPrice };
})();
