import { calculate, drawdown, leaseFromStart, MIN_LEASE, COVER_AGE } from './core.js';

const $ = (id) => document.getElementById(id);
const sgd = (n) => '$' + Math.round(n).toLocaleString('en-SG');
const pc = (n) => (Math.round(n * 1000) / 10).toString() + '%';
const span = (m) => {
  const y = Math.floor(m / 12), r = m % 12;
  return [y && `${y} year${y > 1 ? 's' : ''}`, r && `${r} month${r > 1 ? 's' : ''}`].filter(Boolean).join(' ') || '0 months';
};
const num = (id) => {
  const raw = $(id).value.replace(/[^0-9.]/g, '');
  return raw === '' || isNaN(raw) ? null : Number(raw);
};
const year = new Date().getFullYear();
let summary = '';

const leaseMode = () => document.querySelector('input[name="leaseMode"]:checked').value;
function leaseYears() {
  const v = num('lease');
  if (v === null) return null;
  return leaseMode() === 'start' ? leaseFromStart(Math.floor(v), year) : Math.floor(v);
}

function problem(age, lease, price, valuation) {
  if (age !== null && (age < 18 || age > 99)) return ['age', 'Check the age. It should be between 18 and 99.'];
  if (lease !== null && leaseMode() === 'start' && (num('lease') < 1960 || num('lease') > year)) {
    return num('lease') >= 1000 ? ['lease', `Check the start year. It should be between 1960 and ${year}.`] : null;
  }
  if (lease !== null && leaseMode() === 'left' && (lease < 0 || lease > 99)) return ['lease', 'Check the lease. It should be 99 years or less.'];
  if (price !== null && price > 0 && price < 10000) return ['price', 'Enter the full price, for example 500,000.'];
  if (valuation !== null && valuation > 0 && valuation < 10000) return ['hdb-value', 'Enter the full valuation, for example 490,000.'];
  return null;
}

function update() {
  const age = num('age') === null ? null : Math.floor(num('age'));
  const lease = leaseYears(), price = num('price'), valuation = num('hdb-value');
  const startOk = leaseMode() !== 'start' || (num('lease') >= 1960 && num('lease') <= year);
  $('lease-hint').textContent = leaseMode() === 'start'
    ? (lease !== null && startOk ? `About ${lease} years left on a 99-year lease.` : 'The year the 99-year lease began.')
    : 'Whole years only. HDB’s Map Services shows this for each block.';

  const bad = problem(age, lease, price, valuation);
  ['age', 'lease', 'price', 'hdb-value'].forEach((id) => $(id).setAttribute('aria-invalid', String(!!bad && bad[0] === id)));
  $('cpf-error').textContent = bad ? bad[1] : '';
  const ready = !bad && startOk && age !== null && lease !== null && price > 0;
  $('cpf-empty').hidden = ready;
  $('cpf-output').hidden = !ready;
  if (!ready) return;

  const r = calculate({ age, lease, price, valuation });
  const none = lease <= MIN_LEASE;
  $('out-pct').textContent = pc(r.pct);
  $('out-head').textContent = none ? 'No CPF can be used' : r.pct === 1 ? 'Full CPF usage' : 'CPF usage is pro-rated';
  $('out-why').textContent = none
    ? `The lease needs to have more than ${MIN_LEASE} years left before you can use CPF.`
    : r.pct === 1
      ? `The lease covers the youngest buyer to age ${COVER_AGE} and beyond, so there’s no cut.`
      : `The lease covers the youngest buyer to age ${r.coversTo}, not ${COVER_AGE}. They’d need to be ${r.fullAge} or older for full CPF usage.`;

  // Bar runs from the buyer's age now to 95.
  const covered = Math.min(1, lease / Math.max(1, COVER_AGE - age));
  $('bar-fill').style.width = covered * 100 + '%';
  $('bar-now').textContent = `Age ${age} now`;
  $('bar-note').textContent = r.coversTo >= COVER_AGE ? `Lease covers to ${COVER_AGE}` : `Lease ends at ${r.coversTo}, ${COVER_AGE - r.coversTo} year${COVER_AGE - r.coversTo > 1 ? 's' : ''} short`;

  $('out-cpf').textContent = sgd(r.cpfLimit);
  $('out-cpf-sub').textContent = r.pct < 1 && !none ? `${sgd(r.cpfCut)} less than the full ${sgd(r.base)}` : none ? '' : `100% of ${sgd(r.base)}`;
  $('out-loan').textContent = sgd(r.hdbLoan);
  $('out-loan-sub').textContent = none ? '' : age >= 65 ? 'HDB loans run to age 65, so check with HDB first.' : `${pc(0.75 * r.pct)} of ${sgd(r.base)}`;
  $('out-cov').hidden = r.cov === 0;
  $('out-cov').textContent = r.cov ? `Cash over valuation: ${sgd(r.cov)}. This has to be paid in cash.` : '';
  $('out-work').textContent = none ? '' : r.pct === 1
    ? `${age} + ${lease} = ${age + lease}, which reaches ${COVER_AGE}`
    : `(${lease} − 20) ÷ (95 − ${age} − 20) = ${lease - 20} ÷ ${75 - age} = ${pc(r.pct)}`;

  const lines = [
    'CPF pro-ration estimate',
    `Youngest buyer: ${age}`, `Lease left: ${lease} years`, `Price: ${sgd(price)}`,
    valuation ? `Valuation: ${sgd(valuation)}` : 'Valuation: same as price',
    `CPF usage: ${pc(r.pct)}, up to ${sgd(r.cpfLimit)}`, `HDB loan limit: ${sgd(r.hdbLoan)}`,
  ];
  if (r.cov) lines.push(`Cash over valuation: ${sgd(r.cov)}`);

  // Optional: how long CPF lasts.
  const upfront = num('upfront') ?? 0, loan = num('loan'), rate = num('rate'), years = num('years');
  const show = !none && loan > 0 && rate !== null && rate < 20 && years > 0 && years <= 35;
  $('draw').hidden = !show;
  if (show) {
    const d = drawdown({ cpfLimit: r.cpfLimit, age, upfront, loan, rate, years });
    let head, text;
    if (d.over !== undefined) {
      head = 'CPF paid upfront is over the limit';
      text = `It’s ${sgd(d.over)} more than the ${sgd(r.cpfLimit)} limit, so that amount would need to be in cash.`;
    } else if (d.covered) {
      head = 'CPF can cover every instalment';
      text = `The full loan stays within the limit, with ${sgd(d.spare)} to spare.`;
    } else {
      head = `CPF pays for the first ${span(d.cpfMonths)}`;
      text = `The limit is reached at around age ${d.stopAge}. The last ${span(d.cashMonths)} would be in cash, about ${sgd(d.cashTotal)} in total.`;
    }
    $('draw-monthly').textContent = `${sgd(Math.ceil(d.monthly))} a month`;
    $('draw-head').textContent = head;
    $('draw-text').textContent = text;
    $('draw-warn').textContent = loan > r.hdbLoan ? `This loan is above the ${sgd(r.hdbLoan)} HDB loan limit. A bank loan follows different rules.` : '';
    lines.push(`Loan: ${sgd(loan)} at ${rate}% for ${years} years, ${sgd(Math.ceil(d.monthly))} a month`, `${head}. ${text}`);
  }
  summary = lines.join('\n');
  $('cpf-wa').href = 'https://wa.me/6580989441?text=' + encodeURIComponent(`Hi Ammon, I used your CPF calculator. Can you check this for me?\n\n${summary}`);
}

document.querySelectorAll('#cpf-form [data-money]').forEach((el) => el.addEventListener('blur', () => {
  const v = num(el.id);
  if (v !== null) el.value = v.toLocaleString('en-SG');
}));
document.querySelectorAll('input[name="leaseMode"]').forEach((el) => el.addEventListener('change', () => {
  const start = leaseMode() === 'start';
  $('lease').value = '';
  $('lease').placeholder = start ? '1974' : '46';
  $('lease-label').textContent = start ? 'Lease start year' : 'Years left on the lease';
  update();
}));
$('cpf-form').addEventListener('input', update);
$('cpf-form').addEventListener('submit', (e) => e.preventDefault());
$('cpf-copy').addEventListener('click', async () => {
  const b = $('cpf-copy');
  try {
    await navigator.clipboard.writeText(summary + '\n\nEstimate only. CPF Board and HDB confirm the final amounts.');
    b.textContent = 'Copied';
  } catch { b.textContent = 'Couldn’t copy'; }
  setTimeout(() => { b.textContent = 'Copy results'; }, 1800);
});
update();
