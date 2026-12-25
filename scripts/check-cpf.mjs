import assert from 'node:assert/strict';
import { factor, calculate, drawdown, leaseFromStart } from '../cpf-calculator/core.js';
const near = (a, b, tol = 1) => assert.ok(Math.abs(a - b) <= tol, `${a} is not ${b}`);
// Government examples, 9 May 2019: buyer aged 25, $430,000 flat.
near(factor(25, 55), 0.7, 1e-9); near(factor(25, 65), 0.9, 1e-9); assert.equal(factor(25, 75), 1);
near(calculate({ age: 25, lease: 65, price: 430000 }).cpfLimit, 387000);
// Edges: exactly 95, one year short, lease of 20 and 21, older buyers.
assert.equal(factor(49, 46), 1); near(factor(48, 46), 26 / 27, 1e-9);
assert.equal(factor(80, 20), 0); assert.equal(factor(75, 21), 1); near(factor(73, 21), 0.5, 1e-9); assert.equal(factor(30, 0), 0);
for (let a = 18; a < 100; a++) for (let l = 0; l < 100; l++) { const f = factor(a, l); assert.ok(f >= 0 && f <= 1); if (l) assert.ok(f >= factor(a, l - 1)); }
// Buyer aged 44, 46-year lease, $398,000, $131,555 CPF upfront, $168,900 at 2.6% over 21 years.
const k = calculate({ age: 44, lease: 46, price: 398000 });
near(k.cpfLimit, 333806); near(k.hdbLoan, 250355);
const d = drawdown({ cpfLimit: k.cpfLimit, age: 44, upfront: 131555, loan: 168900, rate: 2.6, years: 21 });
near(d.monthly, 870.49, 0.01); assert.equal(d.cpfMonths, 232); assert.equal(d.cashMonths, 20); near(d.cashTotal, 17112, 5); assert.equal(d.stopAge, 63);
// Price above and below valuation.
assert.equal(calculate({ age: 44, lease: 46, price: 418000, valuation: 398000 }).cov, 20000);
assert.equal(calculate({ age: 44, lease: 46, price: 398000, valuation: 420000 }).base, 398000);
assert.ok(drawdown({ cpfLimit: 100000, age: 40, upfront: 120000, loan: 1000, rate: 0, years: 1 }).over === 20000);
assert.equal(leaseFromStart(1974, 2026), 46); assert.equal(leaseFromStart(2002, 2026), 74);
console.log('PASS: government examples, edge cases, valuation rule, CPF drawdown and lease start year.');
