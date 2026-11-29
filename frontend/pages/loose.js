import {casts, loose} from '../cast-api.js';
import {dimensions, jawLabel, jawOptions, looseLabels} from '../fixtures.js';
import {can, esc, flash, tag} from '../ui.js';

function dimensionLine(row) {
  return '<dl class="measures loose-measures">' + dimensions.map(([key, title]) =>
    '<div><dt>' + title + '</dt><dd>' +
    (row[key] == null ? '<small>未量</small>' : esc(row[key]) + '<small> mm</small>') +
    '</dd></div>').join('') + '</dl>';
}

function nearestLine(row) {
  if (!row.nearest_cast) return '<p class="empty">同向目录件不足，未形成比对。</p>';
  return `<dl class="loose-score">
    <div><dt>最近目录件</dt><dd>${esc(row.nearest_cast)}</dd></div>
    <div><dt>标准化距离</dt><dd>${esc(row.nearest_distance)}</dd></div>
    <div><dt>领先分差</dt><dd>${esc(row.lead_gap ?? '—')}</dd></div>
  </dl>`;
}

function confirmPanel(row, catalogue) {
  if (!can('admin') || row.state === 'confirmed' || row.state === 'withdrawn') return '';
  const options = catalogue.filter(item => item.jaw === row.jaw)
    .map(item => '<option value="' + esc(item.code) + '"' +
      (item.code === row.nearest_cast ? ' selected' : '') + '>' +
      esc(item.code + ' · ' + item.title) + '</option>').join('');
  if (!options) return '<p class="empty">没有同向目录件可供核认。</p>';
  return `<form class="confirm-line" data-confirm="${esc(row.code)}" hidden>
    <label>核认目录件<select name="cast_code">${options}</select></label>
    <button type="submit">确认归属</button>
  </form>
  <button type="button" data-action="confirm-open" data-code="${esc(row.code)}">核认归属</button>`;
}

function cards(rows, catalogue) {
  if (!rows.length) return '<p class="empty">收场还没有登记散件。捡到无号签教具后在右侧按场次登记。</p>';
  const groups = Map.groupBy(rows, row => row.site);
  return Array.from(groups, ([site, list]) => `<section class="loose-site">
    <div class="chest-label"><h3>${esc(site)}</h3><span>${list.length} 件散件</span></div>
    <div class="loose-grid">${list.map(row => `<article class="loose-card state-${esc(row.state)}">
      <div class="slip-top"><span>${esc(row.code)}</span>${jawLabel(row.jaw)}${tag(looseLabels[row.state], 'loose-' + row.state)}</div>
      ${dimensionLine(row)}
      ${nearestLine(row)}
      ${row.pending_reason ? '<p class="loose-reason">' + esc(row.pending_reason) + '</p>' : ''}
      ${row.claimed_cast ? `<p class="loose-owner">归属 <strong>${esc(row.claimed_cast)}</strong>${row.claimed_title ? ' · ' + esc(row.claimed_title) : ''}</p>` : ''}
      ${can('admin') && (row.state === 'claimed' || row.state === 'confirmed') ?
        '<button type="button" data-action="withdraw" data-code="' + esc(row.code) + '">撤回认领</button>' : ''}
      ${confirmPanel(row, catalogue)}
    </article>`).join('')}</div></section>`).join('');
}

function registerForm() {
  if (!can('operator', 'admin')) return '';
  return `<form id="new-loose" class="form-rail">
    <h3>按场次登记散件</h3>
    <label>散件编号<input name="code" placeholder="L-101" pattern="^L-[A-Z0-9-]{1,27}$" required></label>
    <label>收场场次<input name="site" value="东城职校 14:30" required></label>
    <label>牙弓方向<select name="jaw">${jawOptions()}</select></label>
    <div class="measure-form">${dimensions.map(([key, title]) =>
      '<label>' + title + ' (mm，可空一项)<input name="' + key + '" type="number" step=".1" min=".1" max="200"></label>').join('')}</div>
    <p class="hint">三到四道尺寸即可，至少量三道；提交后自动与同向目录件比对。</p>
    <button type="submit">登记并比对</button><p data-status hidden role="status"></p></form>`;
}

export async function loosePage(root) {
  const [rows, catalogue] = await Promise.all([loose.list(), casts.list()]);
  root.innerHTML = `<div class="page-title"><h2>收场散件认领</h2>
    <p>无号签教具按场次登记，用三到四道卡尺读数与同向目录件算标准化距离；距离不超上限且领先分差达门槛才自动认领，撞号留待负责人核认。</p></div>
    <p data-status hidden role="status"></p>
    <div class="bench"><section class="loose-bundle" aria-label="散件">${cards(rows, catalogue)}</section>${registerForm()}</div>`;
  const bundle = root.querySelector('.loose-bundle');

  bundle.addEventListener('click', event => {
    const button = event.target.closest('[data-action]');
    if (!button) return;
    if (button.dataset.action === 'confirm-open') {
      root.querySelector('[data-confirm="' + CSS.escape(button.dataset.code) + '"]').hidden = false;
      button.hidden = true;
      return;
    }
    if (button.dataset.action === 'withdraw') {
      button.disabled = true;
      loose.withdraw(button.dataset.code).then(() => loosePage(root))
        .catch(error => { flash(root, error.message, 'error'); button.disabled = false; });
    }
  });

  bundle.addEventListener('submit', async event => {
    const form = event.target.closest('[data-confirm]');
    if (!form) return;
    event.preventDefault();
    try {
      await loose.confirm(form.dataset.confirm, Object.fromEntries(new FormData(form)).cast_code);
      await loosePage(root);
      flash(root, form.dataset.confirm + ' 已核认');
    } catch (error) {
      flash(root, error.message, 'error');
    }
  });

  const form = root.querySelector('#new-loose');
  if (form) {
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const data = Object.fromEntries(new FormData(form));
      for (const [key] of dimensions) {
        data[key] = data[key] === '' ? null : Number(data[key]);
      }
      if (dimensions.filter(([key]) => data[key] != null).length < 3) {
        flash(form, '至少量三道尺寸再提交', 'error');
        return;
      }
      const submit = form.querySelector('button[type=submit]');
      submit.disabled = true;
      flash(form, '正在比对…');
      try {
        const saved = await loose.register(data);
        await loosePage(root);
        flash(root, saved.code + (saved.auto_claimed ? ' 已自动认领 ' + saved.claimed_cast : ' 已登记，待负责人核认'));
      } catch (error) {
        flash(form, error.message, 'error');
        submit.disabled = false;
      }
    });
  }
}
