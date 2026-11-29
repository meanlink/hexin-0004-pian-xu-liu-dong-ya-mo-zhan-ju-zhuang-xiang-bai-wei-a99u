import {casts, loose} from '../cast-api.js';
import {jawLabel, jawOptions, looseLabels, measuredFields, measures, sealLabels} from '../fixtures.js';
import {bind} from '../forms.js';
import {can, esc, tag, flash} from '../ui.js';

function looseOwner(row) {
  if (!row.loose_owner) return '';
  const label = tag('散件 ' + row.loose_owner + ' · ' + (looseLabels[row.loose_state] || ''),
                    'loose-' + row.loose_state);
  const linked = can('admin') ? ' <a href="#loose" class="loose-link" title="' +
    esc(row.loose_site || '') + '，可在散件页核认">' + label + '</a>' : ' ' + label;
  const withdraw = can('admin') ? ' <button type="button" class="inline-action" data-action="loose-withdraw" data-loose="' +
    esc(row.loose_owner) + '">撤回该归属</button>' : '';
  return linked + withdraw;
}

function samples(rows) {
  if (!rows.length) return '<p class="empty">先登记测绘台上的复制件，再做托槽比对。</p>';
  return rows.map(row => `<article class="sample" data-cast="${esc(row.code)}">
    <div class="sample-meta"><strong>${esc(row.code)}</strong>${jawLabel(row.jaw)}</div>
    <h3>${esc(row.title)}</h3>
    ${measures(row)}
    <footer>${esc(row.mass_g)} g ${tag(sealLabels[row.fill_state] || '未装填')} ${row.slot_code ? esc(row.slot_code) : ''}${looseOwner(row)}</footer>
  </article>`).join('');
}

export async function catalogue(root) {
  root.innerHTML = `<div class="page-title"><h2>教学复制件目录</h2><p>巡展前逐件记录四道卡尺读数和净重；负责人可在此查看散件归属并撤回。</p></div>
    <p data-status hidden role="status"></p>
    <div class="bench"><section class="specimens" aria-label="复制件"></section>${can('operator','admin') ? `<form id="new-cast" class="form-rail">
    <h3>登记上桌复制件</h3><label>教学编号<input name="code" placeholder="E-17" required></label>
    <label>展签名称<input name="title" required></label><label>牙弓方向<select name="jaw">${jawOptions()}</select></label>
    <div class="measure-form">${measuredFields('净重')}</div><button type="submit">写入目录</button>
    <p data-status hidden role="status"></p></form>` : ''}</div>`;
  const target = root.querySelector('.specimens');
  const reload = async () => { target.innerHTML = samples(await casts.list()); };
  await reload();
  bind(root, '#new-cast', async (body, form) => {
    await casts.register(body);
    await reload();
    form.reset();
    flash(form, body.code + ' 已登记');
  });
  target.addEventListener('click', async event => {
    const button = event.target.closest('[data-action="loose-withdraw"]');
    if (!button) return;
    button.disabled = true;
    try {
      const saved = await loose.withdraw(button.dataset.loose);
      await reload();
      flash(root, saved.code + ' 已撤回，目录件可重新认领');
    } catch (error) {
      flash(root, error.message, 'error');
      button.disabled = false;
    }
  });
}
