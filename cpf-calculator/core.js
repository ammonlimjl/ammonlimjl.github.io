// CPF and HDB loan pro-ration when a lease doesn't cover the youngest buyer to 95.
// Whole years only. Matches the worked examples in the 9 May 2019 MND/MOM release
// (age 25: 55-year lease 70%, 65-year lease 90%, 75-year lease 100%).
export const COVER_AGE = 95;
export const MIN_LEASE = 20;        // the lease must be longer than this to use CPF
export const HDB_LTV = 0.75;        // HDB loan limit since 20 Aug 2024

export function factor(age, lease) {
  if (lease <= MIN_LEASE) return 0;
  if (age + lease >= COVER_AGE) return 1;
  return (lease - MIN_LEASE) / (COVER_AGE - age - MIN_LEASE);
}

// Whole years left on a 99-year lease, taking the start month as unknown.
export const leaseFromStart = (start, year) => 98 - (year - start);

export function monthlyPayment(loan, ratePct, years) {
  const n = Math.round(years * 12), r = ratePct / 1200;
  return r === 0 ? loan / n : loan * r / (1 - Math.pow(1 + r, -n));
}

export function calculate({ age, lease, price, valuation }) {
  const value = valuation || price;
  const base = Math.min(price, value);
  const pct = factor(age, lease);
  return {
    pct, base,
    coversTo: age + lease,
    fullAge: COVER_AGE - lease,
    cpfLimit: base * pct,
    cpfCut: base * (1 - pct),
    hdbLoan: base * HDB_LTV * pct,
    cov: Math.max(0, price - value),
  };
}

// How long CPF can pay the instalments before the limit is reached.
export function drawdown({ cpfLimit, age, upfront, loan, rate, years }) {
  const months = Math.round(years * 12);
  const monthly = monthlyPayment(loan, rate, years);
  const left = cpfLimit - upfront;
  if (left < 0) return { over: -left, monthly, months };
  const total = monthly * months;
  if (total <= left) return { monthly, months, covered: true, spare: left - total };
  const cpfMonths = Math.floor(left / monthly);
  return { monthly, months, cpfMonths, cashMonths: months - cpfMonths, cashTotal: total - left, stopAge: Math.floor(age + cpfMonths / 12) };
}
