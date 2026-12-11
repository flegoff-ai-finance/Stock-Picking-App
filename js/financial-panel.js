/* Read-only display for the cached 30-company financial selection panel. */
(function(){
  'use strict';

  const strategies = [
    ['growth_quality', 'Growth Quality'],
    ['high_potential', 'Fort potentiel'],
  ];
  const labels = {
    revenue_latest: 'Chiffre d’affaires · dernier exercice',
    operating_income_latest: 'EBIT · dernier exercice',
    ebitda_latest: 'EBITDA · dernier exercice',
    net_income_latest: 'Résultat net · dernier exercice',
    assets_latest: 'Total des actifs · dernier exercice',
    total_liabilities_latest: 'Total des passifs · dernier exercice',
    total_equity_latest: 'Capitaux propres · dernier exercice',
    total_debt_latest: 'Dette financière · dernier exercice',
    cash_latest: 'Trésorerie · dernier exercice',
    operating_cash_flow_latest: 'Flux opérationnel · dernier exercice',
    capex_latest: 'Capex · dernier exercice',
    revenue_cagr_3y_pct: 'Croissance CA · 3 ans',
    operating_income_cagr_3y_pct: 'Croissance EBIT · 3 ans',
    net_income_cagr_3y_pct: 'Croissance résultat net · 3 ans',
    operating_margin_pct: 'Marge opérationnelle',
    fcf: 'Free Cash Flow',
    fcf_margin_pct: 'Marge FCF',
    roic_pct: 'ROIC',
    net_debt_to_ebitda: 'Dette nette / EBITDA',
    eps_growth_1y_pct: 'Croissance BPA estimée · 1 an',
    eps_growth_5y_pct: 'Croissance BPA estimée · 5 ans',
    forward_pe: 'PER prévisionnel',
    peg: 'PEG classique',
    sharpe_3y: 'Sharpe · 3 ans',
    roe_pct: 'ROE',
  };
  const amountMetrics = new Set([
    'revenue_latest', 'operating_income_latest', 'ebitda_latest', 'net_income_latest',
    'assets_latest', 'total_liabilities_latest', 'total_equity_latest', 'total_debt_latest',
    'cash_latest', 'operating_cash_flow_latest', 'capex_latest', 'fcf',
  ]);
  const financialMetrics = [
    'revenue_latest', 'operating_income_latest', 'ebitda_latest', 'net_income_latest',
    'assets_latest', 'total_liabilities_latest', 'total_equity_latest', 'total_debt_latest',
    'cash_latest', 'operating_cash_flow_latest', 'capex_latest', 'fcf',
    'revenue_cagr_3y_pct', 'operating_income_cagr_3y_pct', 'net_income_cagr_3y_pct',
    'operating_margin_pct', 'fcf_margin_pct', 'roic_pct', 'roe_pct',
    'net_debt_to_ebitda', 'forward_pe', 'eps_growth_1y_pct', 'eps_growth_5y_pct', 'peg', 'sharpe_3y',
  ];
  const statuses = {
    calculated: 'Calculé',
    unavailable: 'Donnée indisponible',
    not_applicable: 'Non applicable',
    impossible: 'Calcul impossible',
    confirmed_eligible: 'Confirmé éligible',
    confirmed_not_eligible: 'Confirmé non éligible',
    unverified: 'Non vérifié',
  };
  const escaped = value => String(value ?? '').replace(/[&<>"']/g, char => ({
    '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;',
  })[char]);
  const number = value => value === null || value === undefined || !Number.isFinite(Number(value))
    ? 'N/D'
    : Number(value).toLocaleString('fr-FR', {maximumFractionDigits:2});
  const metricValue = (key, value) => {
    if (value === null || value === undefined) return 'N/D';
    if (amountMetrics.has(key)) return number(value);
    if (key.endsWith('_pct')) return `${number(value)} %`;
    if (key === 'net_debt_to_ebitda' || key === 'peg') return `${number(value)}x`;
    if (key === 'fcf') return number(value);
    return number(value);
  };

  function financialMetricDetails(instrument){
    const rows = financialMetrics.map(key => {
      const item = instrument.metrics?.[key] || {value:null,status:'unavailable',reason:'Indicateur non produit'};
      const status = statuses[item.status] || item.status || 'Statut inconnu';
      const currency = amountMetrics.has(key) ? ` ${escaped(instrument.quality?.financial_currency || 'devise inconnue')}` : '';
      const period = item.period_end_date ? `<div class="small muted">Période : ${escaped(item.period_end_date)}</div>` : '';
      const reason = item.reason ? `<div class="small muted">${escaped(item.reason)}</div>` : '';
      const source = item.source ? `<div class="small muted">${escaped(item.source)}</div>` : '';
      return `<tr><td>${escaped(labels[key] || key)}</td><td>${escaped(metricValue(key,item.value))}${currency}</td><td>${escaped(status)}${period}${reason}${source}</td></tr>`;
    }).join('');
    const quality = instrument.quality || {};
    const identity = quality.statement_checks?.balance_identity || [];
    const checked = identity.length;
    const coherent = identity.filter(row => row.balance_identity_ok).length;
    const diagnostics = `<tr><td>Identité du bilan</td><td>${coherent}/${checked} périodes vérifiables</td><td>Actifs ≈ passifs + capitaux propres, tolérance 2 %</td></tr><tr><td>Devise des états / cours</td><td>${escaped(quality.financial_currency || 'N/D')} / ${escaped(quality.price_currency || 'N/D')}</td><td>${quality.currency_match ? 'Correspondance' : 'Différentes ou indisponibles'}</td></tr>`;
    return `<details><summary>Indicateurs financiers et qualité des données</summary><div class="table-wrap"><table class="table"><thead><tr><th>Indicateur</th><th>Valeur</th><th>Statut / période / source</th></tr></thead><tbody>${rows}${diagnostics}</tbody></table></div></details>`;
  }

  function factorDetails(row, instrument){
    const factors = Object.entries(row.factors || {}).map(([key, factor]) => {
      const metric = instrument.metrics?.[key] || {};
      const status = statuses[factor.status] || factor.status || 'Statut inconnu';
      const subscore = factor.subscore === null || factor.subscore === undefined ? '—' : `${number(factor.subscore)}/100`;
      const reason = metric.reason ? `<div class="small muted">${escaped(metric.reason)}</div>` : '';
      const source = metric.source ? `<div class="small muted">Source : ${escaped(metric.source)}</div>` : '';
      const date = metric.period_end_date ? `<div class="small muted">Période : ${escaped(metric.period_end_date)}</div>` : '';
      return `<tr><td>${escaped(labels[key] || key)}</td><td>${escaped(metricValue(key, factor.value))}</td><td>${escaped(status)}${reason}${source}${date}</td><td>${number(factor.weight_pct)} %</td><td>${subscore}</td></tr>`;
    }).join('');
    const comparison = instrument.roic_ai_comparison;
    const comparisonRow = comparison ? `<tr><td>ROIC.ai sauvegardé</td><td>${metricValue('roic_pct', comparison.roic_pct)}</td><td>${escaped(comparison.period_end_date)} · snapshot antérieur</td><td>—</td><td>${comparison.difference_pct_points === null ? '—' : `${number(comparison.difference_pct_points)} pts vs Yahoo`}</td></tr>` : '';
    const checks = instrument.quality?.statement_checks?.balance_identity || [];
    const checked = checks.length;
    const coherent = checks.filter(check => check.balance_identity_ok).length;
    const checksRow = `<tr><td>Cohérence du bilan</td><td>${coherent}/${checked} périodes vérifiables</td><td>Actifs vs passifs + capitaux propres, tolérance 2 %</td><td>—</td><td>—</td></tr>`;
    return `<details><summary>Détail des facteurs · ${row.covered_weight_pct} % du poids documenté</summary><div class="table-wrap"><table class="table"><thead><tr><th>Indicateur</th><th>Valeur</th><th>Disponibilité / période</th><th>Poids</th><th>Sous-score</th></tr></thead><tbody>${factors}${comparisonRow}${checksRow}</tbody></table></div></details>`;
  }

  function peaEvidenceDetails(instrument){
    const review = instrument.pea_eligibility || {};
    const urls = (review.source_urls || []).filter(url => /^https:\/\//i.test(url));
    const links = urls.length ? urls.map((url, index) => `<a href="${escaped(url)}" target="_blank" rel="noopener noreferrer">Source ${index + 1}</a>`).join(' · ') : 'Aucune source enregistrée';
    const reviewed = review.reviewed_at || 'Non vérifié';
    const reviewer = review.reviewed_by || 'Non renseigné';
    const reason = review.reason || 'Aucune preuve PEA explicite';
    return `<details><summary>Preuve PEA · ${escaped(statuses[review.status] || review.status || 'Non vérifié')}</summary><div class="small">${escaped(reason)}</div><div class="small muted">Fondement : ${escaped(review.basis || 'N/D')} · Vérifié le ${escaped(reviewed)} par ${escaped(reviewer)}</div><div class="small">${links}</div></details>`;
  }

  function exclusionsTable(result){
    const excluded = (result.all || []).filter(row => !row.eligible);
    if (!excluded.length) return '<p class="small muted">Aucune exclusion par critères financiers dans ce panel.</p>';
    const body = excluded.map(row => {
      const reasons = (row.exclusion_reasons || []).map(reason => `<li>${escaped(reason)}</li>`).join('');
      const missing = (row.missing_data || []).map(item => {
        const reason = item.reason ? ` · ${item.reason}` : '';
        return `<li>${escaped(labels[item.metric] || item.metric)} : ${escaped(statuses[item.status] || item.status)}${escaped(reason)}</li>`;
      }).join('');
      return `<tr><td>${escaped(row.name)}</td><td>${escaped(row.ticker)}</td><td><ul>${reasons}${missing}</ul></td></tr>`;
    }).join('');
    return `<div class="table-wrap"><table class="table"><thead><tr><th>Société</th><th>Ticker</th><th>Motifs d’exclusion / données manquantes</th></tr></thead><tbody>${body}</tbody></table></div>`;
  }

  function rankingTable(result, instrumentByTicker){
    const rows = result.ranked || [];
    if (!rows.length) return '<div class="empty">Aucune société ne satisfait actuellement les critères de cette stratégie avec les données disponibles.</div>';
    const body = rows.map(row => {
      const instrument = instrumentByTicker.get(row.ticker) || {};
      const pea = instrument.pea_eligibility?.status || instrument.pea?.status || 'unverified';
      const peaLabel = pea === 'confirmed_eligible' ? 'Confirmé éligible' : pea === 'confirmed_not_eligible' ? 'Confirmé non éligible' : 'Non vérifié';
      const date = row.last_updated_utc ? new Date(row.last_updated_utc).toLocaleString('fr-FR') : 'Non disponible';
      const factors = factorDetails(row, instrument);
      const metrics = financialMetricDetails(instrument);
      return `<tr><td>${row.rank}</td><td><strong>${escaped(row.name)}</strong><div class="small muted">${escaped(row.ticker)} · ${escaped(row.isin)}</div></td><td><strong>${number(row.score)}</strong> / 100</td><td>${row.covered_weight_pct} %</td><td>${escaped(row.sector || 'Secteur non classé')}</td><td><span class="pill">${escaped(peaLabel)}</span><div class="small muted">Mis à jour : ${escaped(date)}</div>${peaEvidenceDetails(instrument)}</td><td>${factors}${metrics}</td></tr>`;
    }).join('');
    return `<div class="table-wrap"><table class="table"><thead><tr><th>Rang</th><th>Société</th><th>Score final</th><th>Poids couvert</th><th>Secteur</th><th>PEA / date</th><th>Indicateurs et sous-scores</th></tr></thead><tbody>${body}</tbody></table></div>`;
  }

  function render(panel){
    const summary = document.getElementById('financialPanelSummary');
    const tabs = document.getElementById('financialPanelTabs');
    const content = document.getElementById('financialPanelContent');
    const updated = document.getElementById('financialPanelUpdated');
    const status = document.getElementById('financialPanelStatus');
    if (!summary || !tabs || !content) return;

    const latest = panel.generated_at_utc ? new Date(panel.generated_at_utc).toLocaleString('fr-FR') : 'Date inconnue';
    if (updated) updated.textContent = `Yahoo Finance · panel du ${latest}`;
    summary.innerHTML = [
      ['Panel interrogé', `${panel.sample_size}/30`, 'Univers de recherche, sans nouveaux appels ici'],
      ['PEA vérifié', `${panel.counts?.pea_verified ?? 0}/${panel.sample_size}`, 'Les titres non vérifiés restent hors portefeuille'],
      ['Résultats affichés', `${strategies.map(([key]) => panel.strategies?.[key]?.eligible_count ?? 0).join(' / ')}`, 'Growth Quality / Fort potentiel'],
      ['Quota / erreurs', `${panel.counts?.logical_yahoo_requests ?? 0} appels · ${panel.counts?.request_errors ?? 0} erreur(s)`, `Cache local ${panel.request_policy?.cache_ttl_hours ?? 24} h`],
    ].map(([label, value, detail]) => `<div class="card"><span class="tag">${escaped(label)}</span><div class="metric">${escaped(value)}</div><div class="metric-sub">${escaped(detail)}</div></div>`).join('');

    const peaCounts = panel.pea_eligibility?.counts || {};
    const eligibleCount = peaCounts.confirmed_eligible ?? 0;
    const notEligibleCount = peaCounts.confirmed_not_eligible ?? 0;
    const unverifiedCount = peaCounts.unverified ?? panel.sample_size;
    if (status) {
      status.innerHTML = `<strong>Panel de recherche uniquement :</strong> ${panel.sample_size} sociétés. PEA : ${eligibleCount} confirmé(s) éligible(s), ${notEligibleCount} confirmé(s) non éligible(s), ${unverifiedCount} non vérifié(s). Une ligne non vérifiée reste hors portefeuille. Yahoo ne fournit pas l’ISIN dans les métadonnées interrogées ; il est conservé depuis le registre de découverte et doit être confirmé par une preuve primaire.`;
    }

    const instrumentByTicker = new Map((panel.instruments || []).map(instrument => [instrument.ticker, instrument]));
    let active = strategies[0][0];
    const draw = () => {
      tabs.innerHTML = strategies.map(([key, label]) => `<button type="button" class="btn${key === active ? ' active' : ''}" role="tab" aria-selected="${key === active}" data-strategy="${key}">${escaped(label)} · ${panel.strategies?.[key]?.eligible_count ?? 0}</button>`).join('');
      const result = panel.strategies?.[active];
      if (!result) {
        content.innerHTML = '<div class="empty">Résultats de stratégie indisponibles.</div>';
        return;
      }
      content.innerHTML = `<div class="section-head"><h3>${escaped(result.label)}</h3><span>${result.eligible_count} classables · ${result.excluded_count} exclus · Top ${result.ranked.length}</span></div>${rankingTable(result, instrumentByTicker)}<div class="section-head"><h3>Exclusions et données manquantes</h3><span>Motifs spécifiques à cette stratégie</span></div>${exclusionsTable(result)}`;
      tabs.querySelectorAll('[data-strategy]').forEach(button => button.addEventListener('click', () => {
        active = button.dataset.strategy;
        draw();
      }));
    };
    draw();
  }

  async function load(){
    const content = document.getElementById('financialPanelContent');
    if (!content) return;
    try {
      const response = await fetch('./data/financial_selection_panel.json', {cache:'no-store'});
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      render(await response.json());
    } catch (error) {
      content.innerHTML = '<div class="empty"><b>Panel financier indisponible.</b>Le snapshot des 30 sociétés n’est pas publié ou n’a pas pu être chargé.</div>';
      const updated = document.getElementById('financialPanelUpdated');
      if (updated) updated.textContent = 'Données indisponibles';
    }
  }

  window.StockPickingFinancialPanel = {load, render};
  load();
})();
