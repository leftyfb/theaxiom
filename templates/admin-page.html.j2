{% from "branding.html.j2" import product_name %}{% macro transfer_helpers() %}
      function checksumSample(job) {
        if (job?.state !== 'verifying' ||
            !Number.isFinite(job.checksum_bytes) || job.checksum_bytes < 0 ||
            !Number.isFinite(job.expected_bytes) || job.expected_bytes <= 0 ||
            job.checksum_bytes > job.expected_bytes) return null;
        const pass = Number.isInteger(job.checksum_pass) && Number.isInteger(job.checksum_passes) &&
          job.checksum_pass > 0 && job.checksum_pass <= job.checksum_passes ?
          ' pass ' + job.checksum_pass + ' of ' + job.checksum_passes : '';
        return {percent: 100 * job.checksum_bytes / job.expected_bytes, pass};
      }
      const checksumLabel = sample => 'Checksum' + sample.pass + ' verification in progress — ' +
        sample.percent.toFixed(1) + '% read (digest not yet confirmed).';
      function size(bytes) {
        if (!Number.isFinite(bytes) || bytes < 0) return 'Installed';
        const units = ['B', 'kB', 'MB', 'GB', 'TB', 'PB'];
        let i = 0;
        while (bytes >= 1000 && i < units.length - 1) { bytes /= 1000; i++; }
        return bytes.toLocaleString(undefined, {maximumFractionDigits: 2}) + ' ' + units[i];
      }

      function indexStatus(job) {
        if (job?.state !== 'verifying' || !Number.isFinite(job.index_rows)) return null;
        const elapsed = job.index_elapsed_seconds;
        return 'Building search index · ' + job.index_rows.toLocaleString() + ' rows processed' +
          (elapsed > 0 ? ' · ' + Math.round(job.index_rows / elapsed).toLocaleString() + ' rows/s · ' +
            Math.floor(elapsed / 60) + ' min elapsed' : '');
      }

      function transferStatus(job, replacement = false) {
        const state = job?.state;
        if (!['downloading','retrying','verifying','cancelling','publishing','queued','pausing'].includes(state)) return null;
        const stage = {extracting:'Extracting GIS features', generating:'Generating vector tiles',
          packaging:'Packaging PMTiles', ready:'Ready to publish'}[job.conversion_stage];
        if (stage && state === 'verifying') {
          const elapsed = Number.isFinite(job.conversion_started_at) ?
            ' · ' + Math.max(0, Math.floor((Date.now()/1000 - job.conversion_started_at)/60)) + ' min elapsed' : '';
          return {label:stage, text:stage + elapsed, progress:stage + elapsed,
            percent:null, transferPercent:null, verification:true};
        }
        const bytes = job.downloaded_bytes, total = job.expected_bytes;
        const knownBytes = Number.isFinite(bytes) && bytes >= 0;
        const knownTotal = Number.isFinite(total) && total > 0;
        const valid = knownBytes && knownTotal && bytes <= total;
        const percent = valid ? 100 * bytes / total : null;
        const progress = valid ? percent.toFixed(1) + '% · ' + size(bytes) + ' / ' + size(total) :
          knownBytes ? size(bytes) + ' downloaded' + (knownTotal ? ' · expected ' + size(total) : ' · total unknown') :
          knownTotal ? 'Expected ' + size(total) + ' · transferred size unknown' : 'Transfer size unknown';
        const rate = state === 'downloading' && Number.isFinite(job.speed_bytes_per_second) && job.speed_bytes_per_second > 0 ?
          size(job.speed_bytes_per_second) + '/s' +
          (Number.isFinite(job.eta_seconds) && job.eta_seconds >= 0 ?
            ' · ' + Math.ceil(job.eta_seconds / 60) + ' min remaining (transfer only)' : '') : '';
        const indexing = indexStatus(job);
        const label = indexing ? "Building search index" : (replacement ?
          {downloading:'Downloading update', retrying:'Waiting to retry update',
            verifying:'Verifying update', cancelling:'Cancelling update download'} :
          {downloading:'Downloading', retrying:'Waiting to retry', verifying:'Verifying checksum',
            cancelling:'Cancelling download', publishing:'Installing', queued:'Queued', pausing:'Pausing'})[state] || 'Transfer in progress';
        const checksum = checksumSample(job);
        const verification = state === 'verifying' || state === 'publishing';
        return {label, progress, rate, transferPercent: percent, checksum,
          text: indexing || (verification ? label + ' · ' +
            (checksum ? checksumLabel(checksum) : 'Checksum percentage unavailable.') :
            [label, progress, rate].filter(Boolean).join(' · ')),
          percent: indexing ? null : verification ? checksum?.percent ?? null : percent, verification};
      }
{% endmacro %}
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  {% set page = admin_page|default("sources") %}
  <link rel="icon" type="image/svg+xml" href="/favicon.svg">
<link rel="icon" type="image/png" sizes="32x32" href="/favicon.png">
<link rel="shortcut icon" href="/favicon.ico" sizes="any">
<meta name="theaxiom-csrf" content="{{ session_csrf_token|default('') }}">
<meta name="application-name" content="{{ product_name }}">
<title>{{ page|capitalize }} · Administration · {{ product_name }}</title>
  <style>
    :root { font-family: ui-sans-serif, system-ui, sans-serif; color:#17332b; background:#eef4f0; --green:#176b4d; --dark:#123c32; --line:#d4e4db; --muted:#587067; --paper:#fff; --accent:#e2f2e9; }
    * { box-sizing: border-box; }
    body { margin: 0; min-width: 280px; }
    a { color: var(--green); }
    a:focus-visible, button:focus-visible { outline: 3px solid #f1b84b; outline-offset: 3px; }
    .skip { position: fixed; left: 1rem; top: -5rem; z-index: 20; padding: .75rem 1rem; color: #fff; background: var(--dark); border-radius: .45rem; }
    .skip:focus { top: 1rem; }
    .site-header { position: sticky; top: 0; z-index: 10; display: flex; align-items: center; gap: .75rem; padding: .75rem 1rem; background: rgba(255,255,255,.97); border-bottom: 1px solid var(--line); }
    .brand { margin-right: auto; color: var(--dark); font-size: 1.05rem; font-weight: 800; text-decoration: none; }
    main { width: min(100% - 2rem, 70rem); margin: 0 auto; padding: 1.5rem 0 3rem; }
    h1 { margin: 0 0 1.5rem; font-size: clamp(1.6rem, 5vw, 2.4rem); }
    .admin-table td.actions { display: flex; flex-wrap: wrap; gap: .4rem; }
    .button { display: inline-flex; align-items: center; justify-content: center; min-height: 44px; padding: .5rem .85rem; border: 1px solid #aac5b7; border-radius: .6rem; background: #fff; color: var(--green); font: inherit; font-weight: 700; cursor: pointer; text-decoration: none; }
    .badge { display: inline-block; padding: .15rem .5rem; border-radius: .35rem; font-size: .75rem; font-weight: 700; }
    .badge.enabled { color: #176b4d; background: #e2f2e9; }
    .badge.disabled { color: #c0392b; background: #fceaea; }
    .empty { padding: 1.5rem; text-align: center; color: var(--muted); }
    @media print { .site-header { display: none; } }
    #update-availability:empty, #update-sweep-feedback:empty, #source-update-summary,
    #update-notice:has(> #update-availability:only-child:empty) { display:none; }
    #update-notice { position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%); white-space:nowrap; }
    .update-nav-count { margin-left:.35rem; color:#176b4d; background:#e2f2e9; border-radius:.35rem; padding:.1rem .35rem; font-size:.75rem; }
    .update-nav-count[hidden] { display:none; }
    [data-header-updates][hidden]{display:none}
    [data-header-updates]{gap:.25rem;flex-wrap:wrap;text-align:center;max-width:100%}
    [data-header-update-detail]:empty{display:none}
    .site-header [data-header-updates]{margin-left:auto}
    .mobile-admin-toolbar [data-header-updates]{font-size:.8rem;min-width:44px}
    #update-dialog{width:min(46rem,calc(100% - 2rem));max-height:min(80vh,48rem);border:1px solid var(--line);border-radius:.8rem;padding:0;background:#fff;color:var(--dark)}
    #update-dialog::backdrop{background:#0006}#update-dialog>div{padding:1rem;overflow:auto;max-height:80vh}
    #update-dialog header{display:flex;gap:.75rem;align-items:center}#update-dialog header h2{margin:0 auto 0 0}
    #update-dialog-list{list-style:none;padding:0;margin:1rem 0}#update-dialog-list li{border-top:1px solid var(--line);padding:.7rem 0}
    #update-dialog-list label{font-weight:700}#update-dialog-list p{margin:.2rem 0;color:var(--muted)}
    #update-dialog .dialog-actions{display:flex;gap:.5rem;flex-wrap:wrap;position:sticky;bottom:0;background:#fff;padding:.5rem 0}
    @media(max-width:640px){ #update-dialog{width:100%;max-width:none;margin:auto 0 0;height:min(78vh,42rem);border-radius:.8rem .8rem 0 0}}
    #update-review-list, #activity-list { list-style:none; padding:0; margin:1rem 0; }
    #update-review-list li, #activity-list li { border-top:1px solid var(--line); padding:.75rem 0; overflow-wrap:anywhere; }
    #update-review-list p, #activity-list p { margin:.25rem 0; }
    #update-review-list .update-row-heading { display:flex; align-items:center; flex-wrap:wrap; gap:.5rem; }
    #update-review-list .update-row-heading label { font-weight:700; }
    #update-review-list .update-row-heading input { width:1.1rem; height:1.1rem; vertical-align:middle; accent-color:var(--green); }
    #update-review-list .source-actions { margin-top:.4rem; }
    .update-filters { display:flex; flex-wrap:wrap; gap:.6rem; align-items:end; margin-top:1rem; }
    .update-filters label { display:grid; gap:.25rem; font-weight:650; min-width:0; }
    .update-filters input, .update-filters select { width:100%; min-width:0; min-height:44px; padding:.45rem; font:inherit; border:1px solid #aac5b7; border-radius:.4rem; background:white; color:var(--dark); }
    .source-card[id] { scroll-margin-top:5rem; }
    @media (max-width:640px) { .update-filters label { flex:1 1 100%; } #update-review-list .source-actions .button { min-height:44px; } }
    .settings-panel { background: var(--paper); border: 1px solid var(--line); border-radius: .8rem; padding: 1.25rem; margin: 1rem 0 2rem; }
    .settings-panel fieldset { border: 0; margin: 0; padding: 0; }
    .settings-panel label { display: block; font-weight: 650; margin: .8rem 0 .35rem; }
    .settings-panel input, .settings-panel select { font: inherit; width: min(100%, 40rem); padding: .65rem; border: 1px solid #aac5b7; border-radius: .4rem; background: #fff; color: var(--dark); }
    .settings-actions { display: flex; flex-wrap: wrap; gap: .5rem; margin-top: 1rem; }
    .storage-status { display: grid; grid-template-columns: minmax(9rem, 1fr) 2fr; gap: .5rem 1rem; }
    .storage-status dt { font-weight: 650; }
    .storage-status dd { margin: 0; overflow-wrap: anywhere; }
    @media (max-width: 500px) { .storage-status { grid-template-columns: 1fr; } .storage-status dd { margin-bottom: .5rem; } }
    .source-card { background: var(--paper); border: 1px solid var(--line); border-radius: .8rem; padding: 1.25rem; margin: 1rem 0; }
    .source-header { display: flex; align-items: center; gap: .75rem; flex-wrap: wrap; }
    .source-header h3 { margin: 0; overflow-wrap: anywhere; }
    .source-header > div { flex: 1; min-width: 0; }
    .source-symbol img { width: 2rem; height: 2rem; object-fit: contain; vertical-align: middle; }
    .source-symbol { background: var(--accent); border-radius: .6rem; padding: .65rem; font-weight: 800; }
    .source-subtitle, .source-note { color: var(--muted); margin: .35rem 0; }
    [data-zim-replacement-status]:empty { display:none; }
    .source-header [data-field="transfer-summary"] { font-size:.8rem; overflow-wrap:anywhere; }
    .source-header [data-field="replacement-summary-progress"] { height:.45rem; max-width:12rem; }
    [data-zim-replacement="activate"] { background:var(--dark); color:white; }
    .source-actions { display: flex; flex-wrap: wrap; gap: .5rem; margin-top: .75rem; }
    .button:disabled { opacity: .55; cursor: not-allowed; }
    .source-card progress { width: 100%; accent-color: var(--green); height: .9rem; }
    .item-catalog { min-width:0; margin:0; font-size:.9rem; }
    .item-catalog [hidden] { display:none !important; }
    .item-row-progress { grid-column:2; width:100%; height:.45rem; }
    .item-catalog .button { box-sizing:border-box; min-height:36px; padding:.35rem .6rem; font-size:.85rem; line-height:1.3; white-space:normal; }
    .item-catalog-toolbar { display:flex; gap:.45rem; flex-wrap:wrap; }
    .item-catalog-controls,.item-selection { margin-top:.65rem; padding:.7rem; border:1px solid var(--line); border-radius:.55rem; min-width:0; }
    .item-search { display:grid; grid-template-columns:minmax(0,1fr) auto; gap:.4rem; }
    .item-search input,.item-filters select { font:inherit; min-width:0; max-width:100%; box-sizing:border-box; border:1px solid var(--line); background:var(--paper); border-radius:.35rem; padding:.45rem; color:inherit; }
    .item-filters { display:flex; flex-wrap:wrap; align-items:center; gap:.6rem; margin-top:.5rem; }
    .item-filters label { display:flex; gap:.3rem; align-items:center; }
    .item-caption,.item-message { font-size:.8rem; color:var(--muted); margin:.45rem 0 0; overflow-wrap:anywhere; }
    .item-message { color:var(--dark); font-weight:600; }
    .item-action-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:.4rem; align-items:start; }
    .item-catalog .item-action-menu { margin:0; padding:0; border:0; min-width:0; }
    .item-action-menu > summary { width:100%; list-style:none; }
    .item-action-menu > summary::-webkit-details-marker { display:none; }
    .item-menu-options { display:grid; gap:.3rem; margin-top:.3rem; }
    .item-menu-options > button { width:100%; }
    .item-catalog .item-primary { background:var(--green); border-color:var(--green); color:white; }
    .item-download-status { margin-top:.6rem; padding-top:.55rem; border-top:1px solid var(--line); }
    .item-download-status p { margin:0 0 .3rem; font-size:.8rem; overflow-wrap:anywhere; }
    .item-results { margin-top:.55rem; }
    .item-row { display:grid; grid-template-columns:auto minmax(0,1fr); gap:.25rem .45rem; padding:.7rem 0; border-bottom:1px solid var(--line); }
    .item-row input[type=checkbox] { margin:.2rem 0 0; align-self:start; accent-color:var(--green); }
    .item-title { font-weight:650; color:var(--dark); overflow-wrap:anywhere; }
    .item-row-detail { grid-column:2; font-size:.8rem; color:var(--muted); overflow-wrap:anywhere; }
    .item-row-status { grid-column:2; font-size:.8rem; font-weight:600; color:var(--green); overflow-wrap:anywhere; }
    .item-row-actions { grid-column:2; display:flex; gap:.35rem; flex-wrap:wrap; align-items:center; }
    .item-row-actions .button { font-size:.8rem; }
    .item-row-actions .danger-action { color:#a12820; border-color:#d7aaa5; }
    .item-pagination { display:flex; justify-content:space-between; gap:.35rem; align-items:center; margin-top:.55rem; font-size:.8rem; color:var(--muted); }
    @media (pointer:coarse) { .item-catalog .button,.item-search input,.item-filters select { min-height:44px; } }
    @media (max-width:360px) { .item-catalog-controls,.item-selection { padding:.45rem; } .item-action-grid { grid-template-columns:1fr; } }
    .source-card { padding: 0; margin: .65rem 0; }
    .source-row { position:relative; margin:.65rem 0; }
    .source-row > .source-card { margin:0; }
    .source-row > .group-select { position:absolute; z-index:1; left:.7rem; top:.75rem; width:2rem; min-height:36px; justify-content:center; }
    .source-row:has(> .group-select:not([hidden])) > .source-card > summary { padding-left:3.25rem; }
    .source-order-controls:not([hidden]) { display:flex; align-items:center; gap:.35rem; margin-block:.25rem; }
    .source-row:has(> .source-order-controls:not([hidden])) > .group-select { top:3.25rem; }
    [data-order-grip] { touch-action:none; cursor:grab; padding:.4rem .65rem; font-size:1.2rem; }
    .source-row.order-drop-target > .source-card { outline:2px solid var(--green); }
    .source-row.publication-divider { border-top:1px solid var(--line); padding-top:.65rem; margin-top:1rem; }
    .source-row[hidden] { display:none !important; }
    .source-card > summary { padding: .65rem .85rem; list-style:none; flex-wrap:nowrap; }
    .source-card > summary .source-symbol { width:2.4rem; text-align:center; padding:.5rem .15rem; flex:none; }
    .source-card > summary .source-subtitle { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; margin:.15rem 0; }
    .source-card > summary .compact-publication { display:block; }
    .source-card > summary .badge { max-width:11rem; text-align:right; }
    .source-card > summary .summary-progress { display:block; max-width:12rem; height:.45rem; margin-top:.25rem; }
    @media(max-width:550px) {
      .source-card > summary { flex-wrap:wrap; gap:.4rem; align-items:center; }
      .source-card > summary .source-symbol { width:2rem; }
      /* Reserve a full first row for the icon and title, even during transfers. */
      .source-card > summary > div { flex:1 1 calc(100% - 2.5rem); min-width:0; }
      .source-card > summary .badge { margin-left:2.4rem; max-width:calc(100% - 4rem); }
      .source-card > summary .summary-progress { flex:1 1 100%; max-width:none; margin:.2rem 0 0 2.4rem; }
      .source-card > summary::after { margin-left:auto; }
    }
    .source-card > summary::-webkit-details-marker { display: none; }
    .source-card > summary::after { content: '▾'; color: var(--green); margin-left: .25rem; }
    .source-card[open] > summary::after { content: '▴'; }
    .source-metadata > div[hidden], .source-details > [hidden] { display: none; }
    .source-metadata:not(:has(dd:not(:empty))) { display: none; }
    .source-expanded { padding: .8rem 1rem 1rem; border-top: 1px solid var(--line); }
    .source-card > summary .source-subtitle { font-weight: 400; font-size: .9rem; }
    .source-card > summary h3 { font-size: 1.05rem; }
    .source-card > summary .source-symbol { flex-shrink: 0; }
    .source-card > summary .badge { flex-shrink: 0; }
    .compact-publication { font-size: .8rem; color: var(--muted); }
    .source-card details { margin-top: 1rem; border-top: 1px solid var(--line); padding-top: .6rem; }
    .source-card summary { cursor: pointer; font-weight: 650; min-height: 44px; color: var(--green); }
    .source-card summary:focus-visible { outline: 3px solid #f1b84b; }
    .source-card [hidden] { display: none !important; }
    .source-live:not(:has(> :not([hidden]))) { display: none; }
    .source-live { margin-top: .4rem; }
    /* The header remains visible when a card is expanded. Keep one transfer
       display; detailed fields remain a fallback when no header sample exists. */
    .source-card:has(> summary [data-field="transfer-summary"]:not([hidden]))
      :is([data-field="metrics"], [data-field="transfer"], [data-field="rate"],
          [data-field="verification-label"], [data-field="verification"],
          [data-field="replacement-progress"]) { display:none !important; }
    .source-card:has(> summary [data-field="replacement-summary-progress"]:not([hidden]))
      [data-zim-replacement-status] { display:none !important; }
    .source-card[data-native-phase="true"][open] > summary [data-field="transfer-summary"],
    .source-card[data-native-phase="true"][open] > summary [data-field="summary-progress"],
    .source-card[data-native-phase="true"][open] > summary [data-field="replacement-summary-progress"],
    .source-card[data-native-phase="true"] [data-zim-replacement-status],
    .source-card[data-native-phase="true"] [data-field="replacement-progress"],
    .source-card[data-native-phase="true"] [data-field="transfer"],
    .source-card[data-native-phase="true"] [data-field="metrics"] { display:none !important; }
    .source-expanded .source-actions { align-items: flex-start; gap: .4rem; margin-top: .45rem; }
    .source-expanded .source-actions .button { box-sizing: border-box; min-height: 36px; padding: .25rem .6rem; font-size: .9rem; line-height: 1.25; }
    @media (pointer: coarse) { .source-expanded .source-actions .button { min-height: 44px; } }
    .source-actions .danger-action { color: #a12820; border-color: #d7aaa5; }
    .source-expanded .source-note:empty, #source-form-feedback:empty, [data-pdf-feedback]:empty { display: none; }
    .source-metadata { display:flex; flex-wrap:wrap; gap:.3rem 1rem; margin:.6rem 0; font-size:.9rem; }
    .source-metadata div { display:flex; gap:.35rem; }
    .source-metadata dt { font-weight:650; }
    .source-metadata dd { margin:0; overflow-wrap:anywhere; }
    .source-card .source-more-actions { margin: 0; padding: 0; border: 0; }
    .source-more-actions[open] { flex-basis: 100%; }
    .source-more-actions > summary { gap: .35rem; }
    .source-more-actions > summary::-webkit-details-marker { display: none; }
    .source-more-actions > summary::before { content: '▸' / ''; }
    .source-more-actions[open] > summary::before { content: '▾' / ''; }
    .source-technical, .source-rights { margin-top:.6rem; font-size:.9rem; min-width:0; }
    .source-technical > summary, .source-rights > summary { cursor:pointer; color:var(--green); font-weight:650; }
    .source-technical .storage-status, .source-rights .storage-status { gap:.25rem .6rem; margin:.5rem 0; }
    .source-rights dl { overflow-wrap:anywhere; }
    .source-rights-editor { display:grid; grid-template-columns:minmax(0,1fr); gap:.5rem; margin:.5rem 0; }
    .source-rights-editor[hidden] { display:none; }
    .source-rights-editor label { display:grid; gap:.2rem; min-width:0; }
    .source-rights-editor input,.source-rights-editor select { width:100%; min-width:0; font:inherit; }
    .source-rights-actions { display:flex; flex-wrap:wrap; gap:.4rem; align-items:center; }
    @media(min-width:768px){.source-rights-editor {grid-template-columns:repeat(2,minmax(0,1fr))}}

    [data-field="acquisition-history"] { white-space:pre-line; }
    .busy-indicator { display:flex; align-items:center; gap:.6rem; margin:.6rem 0; }
    .busy-indicator[hidden] { display:none; }
    .busy-spinner { display:inline-block; flex:none; width:1rem; height:1rem; border:2px solid currentColor; border-right-color:transparent; border-radius:50%; animation: source-spin .8s linear infinite; }
    @keyframes source-spin { to { transform:rotate(360deg); } }
    @media (prefers-reduced-motion: reduce) { .busy-spinner { animation:none; } }
    .source-live p { margin: .4rem 0; }
    .source-details { overflow-wrap: anywhere; }
    .admin-nav { display:flex; flex-wrap:wrap; gap:.5rem; margin-bottom:1.5rem; }
    .admin-nav a[aria-current="page"] { background:var(--dark); color:white; }
    .source-filters { background:var(--paper); border:1px solid var(--line); border-radius:.8rem; padding:1rem; margin:1rem 0; }
    .source-filters > summary, .group-panel > summary, #source-editor-groups > summary, .membership-section > summary, #source-advanced > summary { display:list-item; list-style-position:inside; }
    .source-filters summary { cursor:pointer; font-weight:700; color:var(--green); }
    #filtered-action-feedback { position: fixed; z-index: 2; bottom: 1rem; right: 1rem;
      max-width: min(28rem, calc(100vw - 2rem)); margin: 0; padding: .65rem .85rem;
      background: var(--dark); color: white; border-radius: .45rem; }
    #catalog-feedback:empty { margin:0; padding:0; }
    .source-selection-bar { display:flex; align-items:center; gap:.75rem; padding:.35rem .8rem; margin:.35rem 0; color:var(--muted); flex-wrap:wrap; }
    .source-selection-bar label { display:flex; align-items:center; gap:.45rem; cursor:pointer; font-size:.9rem; }
    .source-selection-bar input { width:1.2rem; height:1.2rem; margin:0; accent-color:var(--green); }
    .source-filter-toggle { display:inline-flex; align-items:center; justify-content:center; gap:.35rem; min-height:44px; }
    .source-filter-toggle[aria-expanded="true"] { background:var(--dark); color:white; }
    .source-filter-toggle svg { width:1.2rem; height:1.2rem; flex:none; }
    .source-search-row { display:flex; align-items:center; gap:.5rem; flex-wrap:wrap; }
    .source-browse-tools { margin-left:auto; display:flex; align-items:center; flex-wrap:wrap; gap:.5rem; max-width:100%; }
    .source-browse-tools input { flex:1 1 12rem; min-width:0; width:20rem; min-height:44px; padding:.55rem .7rem; font:inherit; border:1px solid #aac5b7; border-radius:.4rem; background:white; color:var(--dark); }
    #source-selection-panel { margin:.5rem 0; padding:.65rem .8rem; }
    #source-selection-panel:not(.has-selection) { background:transparent; border-color:transparent; padding:0; }
    #source-selection-panel .source-selection-bar { padding:0; margin:0; }
    #source-selection-panel #source-filter-count { margin-left:auto; }
    #source-selection-panel #bulk-actions { margin-top:.65rem; }
    #source-selection-panel #group-panel { margin:.65rem 0 0; padding:.6rem .7rem; }
    #source-order-feedback:empty { display:none; }
    .sources-heading { margin-bottom:.75rem; }
    .source-search-row #source-add { background:var(--dark); color:white; }
    #source-selection-panel .source-actions { margin:0; }
    #source-selection-panel .primary-action { background:var(--dark); color:white; }
    #bulk-actions { align-items:flex-start; }
    #bulk-more-actions { position:relative; }
    #bulk-more-actions > summary { display:block; list-style:none; }
    #bulk-more-actions > div { position:absolute; z-index:1; min-width:min(15rem, 80vw); padding:.45rem;
      background:var(--paper); border:1px solid var(--line); border-radius:.5rem; box-shadow:0 .25rem .8rem #1232; }
    @media (max-width: 560px) {
      .source-browse-tools { margin-left:0; width:100%; }
      #bulk-more-actions > div { position:static; min-width:0; }
      #bulk-preview-row { align-items:flex-start; flex-direction:column; }
    }
    #bulk-more-actions button { display:block; width:100%; text-align:left; padding:.5rem; }
    #bulk-preview-result { border-top:1px solid var(--line); margin-top:.65rem; padding-top:.65rem; }
    #bulk-preview-result p { margin:.2rem 0; }
    #bulk-preview-row { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:.5rem; }
    #bulk-preview-details { margin-top:.5rem; }
    #bulk-action-note:not(:empty) { margin:.4rem 0 0; }
    #bulk-action-note:empty, #bulk-queue-feedback:empty { display:none; }
    .source-filters .editor-grid { grid-template-columns:repeat(auto-fit,minmax(145px,1fr)); margin:.5rem 0; }
    .source-card[hidden] { display:none !important; }
    .group-panel { background:var(--paper); border:1px solid var(--line); border-radius:.8rem; padding:1rem; margin:1rem 0; }
    .group-panel summary { cursor:pointer; font-weight:700; color:var(--green); }
    .source-card .source-organization { margin-top:.6rem; padding-top:.6rem; font-size:.9rem; min-width:0; }
    .source-organization > summary { display:list-item; list-style-position:inside; min-height:36px; }
    .organization-summary-count { font-size:.8rem; font-weight:400; color:var(--muted); overflow-wrap:anywhere; }
    .source-organization-body { min-width:0; }
    .source-membership-kind { display:grid; grid-template-columns:minmax(6.5rem,auto) minmax(0,1fr) auto; align-items:center; gap:.35rem .6rem; margin:.35rem 0; }
    .membership-kind-label { font-weight:650; }
    .source-membership-chips { display:flex; align-items:center; gap:.25rem; flex-wrap:wrap; min-width:0; }
    .source-membership-chips .membership-chip { border-radius:1rem; font-size:.82rem; padding:.2rem .55rem; min-height:32px; max-width:100%; text-align:left; white-space:normal; overflow-wrap:anywhere; font-weight:500; }
    .membership-empty { color:var(--muted); font-size:.82rem; }
    .membership-add { min-height:32px; padding:.2rem .55rem; font-size:.82rem; font-weight:650; }
    .membership-add[aria-expanded="true"] { background:var(--accent); }
    .membership-picker-content { grid-column:1 / -1; min-width:0; padding:.5rem; border:1px solid var(--line); border-radius:.5rem; background:#f8fbf9; }
    .membership-picker-content input { width:100%; min-width:0; min-height:36px; padding:.35rem .5rem; font:inherit; border:1px solid #aac5b7; border-radius:.35rem; color:var(--dark); background:white; }
    .membership-picker-content input:focus-visible { outline:3px solid #f1b84b; outline-offset:1px; }
    [data-membership-options] { list-style:none; padding:0; max-height:11rem; overflow-y:auto; margin:.3rem 0; }
    [data-membership-options] li { margin:0; padding:0; min-width:0; }
    [data-membership-options] .membership-result { display:block; width:100%; border:0; border-radius:.25rem; background:transparent; color:var(--dark); padding:.3rem .5rem; min-height:30px; font:inherit; text-align:left; overflow-wrap:anywhere; cursor:pointer; }
    [data-membership-options] .membership-result:hover, [data-membership-options] .membership-result:focus-visible { background:var(--accent); outline-offset:-2px; }
    .membership-create-row { display:flex; align-items:center; flex-wrap:wrap; gap:.35rem; border-top:1px solid var(--line); padding-top:.4rem; }
    .membership-create-row input { flex:1 1 9rem; width:auto; }
    .membership-create-row .button { min-height:36px; padding:.25rem .6rem; font-size:.85rem; }
    .membership-manage { margin:.4rem 0 0; font-size:.85rem; }
    @media(max-width:480px) {
      .source-membership-kind { grid-template-columns:minmax(0,1fr) auto; gap:.25rem .4rem; }
      .source-membership-chips { grid-column:1 / -1; grid-row:2; }
      .membership-add { grid-column:2; grid-row:1; }
    }
    @media(pointer:coarse) {
      .source-organization > summary, .source-membership-chips .membership-chip, .membership-add,
      .membership-picker-content input, .membership-create-row .button, [data-membership-options] .membership-result { min-height:44px; }
    }
    @media(max-width:640px) {
      /* Keep the inline Add action compact without shrinking other touch controls. */
      .membership-add { min-height:32px; min-width:44px; padding:.2rem .55rem; }
    }
    .group-select { display:flex; align-items:center; gap:.35rem; font-size:.8rem; color:var(--muted); }
    .group-select[hidden], [hidden] { display:none !important; }
    .group-select input { width:1.2rem; height:1.2rem; accent-color:var(--green); }
    #source-dialog, #source-guide, #selection-file-dialog { width: min(42rem, calc(100% - 2rem)); max-height: calc(100% - 2rem); overflow: auto; border: 1px solid var(--line); border-radius: .85rem; padding: clamp(1rem, 4vw, 1.75rem); color: var(--dark); background: var(--paper); }
    #source-dialog::backdrop, #source-guide::backdrop, #selection-file-dialog::backdrop { background: rgba(18,60,50,.55); }
    #selection-file-matches { overflow-wrap: anywhere; }
    #selection-file { max-width: 100%; }
    #source-dialog h3 { margin: 0; font-size: 1.4rem; }
    .editor-grid { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 1rem; margin: 1rem 0; }
    #source-form fieldset { min-inline-size: 0; border: 1px solid #aac5b7; border-radius: .4rem; }
    #source-form legend { font-weight: 650; }
    .editor-wide { grid-column: 1 / -1; }
    .editor-grid > div { min-width: 0; }
    .editor-grid label { display: block; font-weight: 650; margin-bottom: .35rem; }
    .editor-grid input, .editor-grid select, .editor-grid textarea { display: block; width: 100%; min-width: 0; min-height: 44px; padding: .65rem; font: inherit; border: 1px solid #aac5b7; border-radius: .4rem; color: var(--dark); background: white; }
    .editor-grid textarea { min-height: 5rem; resize: vertical; }
    .editor-grid small { display: block; margin-top: .3rem; color: var(--muted); }
    #source-dialog :focus-visible { outline: 3px solid #f1b84b; outline-offset: 2px; }
    #source-editor-groups { border:0; margin:1rem 0; padding:0; min-width:0; }
    #source-editor-groups > summary { cursor:pointer; font-weight:700; color:var(--green); padding:.6rem 0; border-top:1px solid var(--line); }
    .membership-section { border:1px solid var(--line); border-radius:.5rem; padding:.65rem; margin:.5rem 0; }
    .membership-section summary { cursor:pointer; font-weight:650; color:var(--green); }
    .membership-options { display:grid; grid-template-columns:repeat(auto-fit,minmax(145px,1fr)); gap:.35rem; max-height:12rem; overflow:auto; margin-top:.5rem; }
    .membership-option { display:flex; align-items:center; gap:.45rem; padding:.3rem; overflow-wrap:anywhere; }
    .membership-option input { flex:none; width:1.1rem; height:1.1rem; accent-color:var(--green); }
    #editor-new-tag { width:100%; min-height:44px; padding:.6rem; font:inherit; border:1px solid #aac5b7; border-radius:.4rem; }
    #source-advanced { border-top: 1px solid var(--line); padding-top: .8rem; }
    #source-advanced summary { cursor: pointer; color: var(--green); font-weight: 650; padding: .5rem 0; }
    .editor-actions { display: flex; justify-content: flex-end; flex-wrap: wrap; gap: .5rem; margin-top: 1rem; }
    .editor-save { background: var(--green); color: white; }
    #source-form-feedback { color: #a12820; overflow-wrap: anywhere; }
    #source-help { border-top: 1px solid var(--line); margin-top: 1rem; padding-top: .75rem; font-size: .9rem; }
    @media (max-width: 550px) { .editor-grid { grid-template-columns: minmax(0,1fr); } }

    .mobile-admin-toolbar, .mobile-selection, .mobile-sheet, .desktop-library-link { display:none; }
    @media (min-width: 641px) {
      .site-header, .admin-nav, .sources-admin .source-search-row { display:none; }
      .sources-admin .sources-heading, .sources-admin #update-availability {
        position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%); white-space:nowrap; }
      main { padding-top:0; }
      main:not(.sources-admin) > h1 { margin-top:.75rem; }
      .mobile-admin-toolbar { position:sticky; top:0; z-index:10; display:flex;
        align-items:center; flex-wrap:wrap; gap:.5rem; padding:.55rem .75rem;
        background:var(--paper); border-bottom:1px solid var(--line); }
      .desktop-library-link { display:block; margin:0 1rem 0 0; }
      .mobile-admin-toolbar > details:first-of-type { margin-right:auto; }
      .mobile-admin-toolbar svg { width:1.2rem; height:1.2rem; }
      .mobile-admin-toolbar .button { padding:.35rem .65rem; min-height:40px; }

      .sources-admin #mobile-source-search { flex-basis:100%; }
      .sources-admin #mobile-source-search input { width:100%; min-height:40px; font:inherit; padding:.5rem;
        border:1px solid #aac5b7; border-radius:.5rem; }
      .sources-admin #source-overview { display:flex; gap:.75rem; align-items:center; flex-wrap:wrap; padding:.35rem .75rem; }
      .sources-admin #mobile-selection:not([hidden]) { position:sticky; top:var(--sources-toolbar-height, 58px);
        z-index:9; display:flex; gap:.75rem; align-items:center;
        flex-wrap:wrap; background:var(--paper); padding:.5rem .75rem; border:1px solid var(--line); border-radius:.6rem; }
      .sources-admin #mobile-selection label { display:flex; align-items:center; gap:.4rem; order:-1; }
      .sources-admin #mobile-selection input { width:1.2rem; height:1.2rem; accent-color:var(--green); }
      .sources-admin #mobile-selection .primary-action { background:var(--dark); color:white; }
      .sources-admin #mobile-selection #group-count { flex:1; }
      .sources-admin #source-selection-panel { display:none; }
      .sources-admin .source-header > div { display:grid; grid-template-columns:minmax(0,1fr) auto; column-gap:1rem; }
      .sources-admin .source-header h3, .sources-admin .source-header .source-subtitle,
      .sources-admin .source-header [data-field="transfer-summary"],
      .sources-admin .source-header [data-field="replacement-summary-progress"] { grid-column:1; }
      .sources-admin .source-header .compact-publication { grid-column:2; grid-row:1 / span 2;
        align-self:center; text-align:right; max-width:12rem; }
      body:not(.reordering) .sources-admin .source-order-controls { display:none; }
      body:not(.reordering) .sources-admin .source-row > .group-select { top:.75rem; }
      body.reordering .sources-admin .source-order-controls:not([hidden]) { display:flex; }
      body.selection-actions-open .sources-admin #source-selection-panel { display:block; }
    }
    @media (max-width: 640px) {
      .compact-admin .site-header, .compact-admin .admin-nav, .compact-admin .sources-heading,
      .compact-admin .source-search-row, .compact-admin #source-selection-panel,
      .compact-admin > main > #group-panel { display:none; }
      .compact-admin main { width:calc(100% - 1rem); padding:0 0 3rem; }
      .compact-admin main > h1 { margin:.7rem 0; font-size:1.4rem; }
      .compact-admin .settings-panel { margin:.6rem 0 1rem; padding:.85rem; }
      .compact-admin .mobile-admin-toolbar { position:sticky; top:0; z-index:10; display:grid;
        grid-template-columns:minmax(0,1fr) 44px; align-items:center; gap:.25rem;
        margin:0 -.5rem; padding:.35rem .5rem;
        border-bottom:1px solid var(--line); background:var(--paper); }
      .compact-admin .sources-admin .mobile-admin-toolbar {
        grid-template-columns:minmax(0,1fr) repeat(4,44px);
      }
      .mobile-admin-toolbar .button, .mobile-selection .button { padding:.35rem .45rem; }
      .mobile-admin-toolbar > details > summary,
      .mobile-admin-toolbar > button, .mobile-admin-toolbar > span > button {
        min-width:44px; min-height:44px; width:100%;
      }
      #mobile-admin-navigation { grid-column:1; grid-row:1; min-width:0; }
      #mobile-admin-navigation > summary { width:auto; max-width:100%; white-space:nowrap; }
      #mobile-search-toggle { grid-column:2; grid-row:1; }
      #mobile-filter-control { grid-column:3; grid-row:1; min-width:0; }
      #mobile-add-control { grid-column:4; grid-row:1; }
      #mobile-admin-menu { grid-column:-2; grid-row:1; }
      #mobile-admin-menu > summary { font-size:1.25rem; }
      .mobile-admin-toolbar > [data-header-updates] { grid-column:1 / -1; grid-row:2; min-width:0; }
      .mobile-admin-toolbar > [data-header-updates] span { overflow-wrap:anywhere; }
      #mobile-source-search { grid-column:1 / -1; grid-row:3; min-width:0; }
      #mobile-filter-control .source-filter-label { display:none; }
      #mobile-filter-control #source-filter-toggle { position:relative; gap:0; }
      #mobile-filter-control #source-filter-active:not([hidden]) {
        position:absolute; right:2px; top:2px; border-radius:.5rem;
        padding:0 .2rem; font-size:.65rem; line-height:1rem;
        color:white; background:var(--green);
      }
      #mobile-filter-control #source-filter-active[hidden] { display:none; }
      @media (min-width: 520px) {
        .compact-admin .mobile-admin-toolbar:has(> [data-header-updates]:not([hidden])) {
          grid-template-columns:max-content minmax(0,1fr) 44px;
        }
        .compact-admin .sources-admin .mobile-admin-toolbar:has(> [data-header-updates]:not([hidden])) {
          grid-template-columns:max-content repeat(3,44px) minmax(0,1fr) 44px;
        }
        .mobile-admin-toolbar > [data-header-updates] { grid-column:-3; grid-row:1; }
      }
      #mobile-filter-control #source-filter-toggle[aria-expanded="false"] { background:var(--accent); }
      .compact-admin:has(.mobile-selection:not([hidden])) main { padding-bottom:8rem; }
      .mobile-admin-toolbar svg { width:1.15rem; height:1.15rem; }

      #mobile-source-search { flex-basis:100%; }
      #mobile-source-search input { width:100%; min-height:44px; font:inherit; padding:.5rem;
        border:1px solid #aac5b7; border-radius:.5rem; }
      .compact-admin #source-filter-count { display:block; margin:.4rem 0; }
      .compact-admin .source-row .source-card { margin:.4rem 0; }
      .compact-admin:not(.reordering) .source-order-controls { display:none; }
      .compact-admin:not(.reordering) .source-row > .group-select { top:.55rem; }
      .mobile-selection label { display:flex; align-items:center; gap:.25rem; min-height:44px; font-size:.85rem; }
      .mobile-selection input { width:1.2rem; height:1.2rem; accent-color:var(--green); }
      .mobile-selection .primary-action { background:var(--dark); color:white; }
      .compact-admin .mobile-selection { display:flex; position:fixed; z-index:11; bottom:0; inset-inline:0;
        align-items:center; flex-wrap:wrap; gap:.35rem; background:var(--paper); border-top:1px solid var(--line);
        padding:.35rem .5rem calc(.35rem + env(safe-area-inset-bottom)); }
      .mobile-selection #group-count { flex:1; min-width:4rem; }
      .compact-admin .mobile-sheet[open] { display:block; position:fixed; inset:auto 0 0;
        width:100%; max-width:none; max-height:85dvh; margin:0; overflow:auto;
        padding:1rem 1rem calc(1rem + env(safe-area-inset-bottom)); color:var(--dark);
        border:1px solid var(--line); border-radius:1rem 1rem 0 0; background:var(--paper); }
      .mobile-sheet::backdrop { background:#123c3266; }
      .mobile-sheet-header { display:flex; align-items:center; justify-content:space-between; gap:.5rem; }
      .mobile-sheet-header h2 { margin:0; }
      #mobile-filters-apply { width:100%; background:var(--dark); color:white; }
      #mobile-actions-sheet > .group-panel:not(:has(#bulk-group-fields:not([hidden]))) { display:none; }
      .mobile-sheet .source-filters, .mobile-sheet .group-panel { margin:.5rem 0; padding:.5rem; }
      .mobile-sheet #bulk-more-actions > div { position:static; }
    }
    /* Landscape phones can cross the desktop breakpoint. Reserve room for
       all primary controls before allocating a separate update/search row. */
    @media (min-width:641px) and (max-width:1000px) {
      .mobile-admin-toolbar { gap:.35rem; }
      .mobile-admin-toolbar > .desktop-library-link { margin:0 .35rem 0 0; }
      .mobile-admin-toolbar > details:first-of-type { margin-right:auto; }
      .mobile-admin-toolbar > details > summary.button,
      .mobile-admin-toolbar > button.button, .mobile-admin-toolbar > span > button.button {
        min-height:44px; min-width:44px;
      }
      .mobile-admin-toolbar > #mobile-admin-menu { order:1; }
      .mobile-admin-toolbar > [data-header-updates] {
        order:2; flex:0 0 100%; min-width:0;
      }
      .mobile-admin-toolbar > #mobile-source-search { order:3; min-width:0; }
      #mobile-filter-control .source-filter-label { display:none; }
      #mobile-filter-control #source-filter-toggle { position:relative; gap:0; }
      #mobile-filter-control #source-filter-active:not([hidden]) {
        position:absolute; right:2px; top:2px; border-radius:.5rem;
        padding:0 .2rem; font-size:.65rem; line-height:1rem;
        color:white; background:var(--green);
      }
      #mobile-filter-control #source-filter-active[hidden] { display:none; }
    }
    /* Menus share the sticky toolbar as their containing block. They never
       inherit an off-screen trigger position or sit behind other controls. */
    .mobile-admin-toolbar:has(> details[open]) { z-index:12; }
    .mobile-admin-toolbar > details { position:static; }
    .mobile-admin-toolbar > details > summary { list-style:none; }
    .mobile-admin-toolbar > details > summary::-webkit-details-marker { display:none; }
    .mobile-admin-toolbar > details:not([open]) > div { display:none; }
    .mobile-admin-toolbar > details[open] > div {
      position:absolute; top:100%; left:.5rem; right:auto; z-index:2;
      display:grid; width:max-content; min-width:min(12rem,calc(100% - 1rem));
      max-width:calc(100% - 1rem); max-height:calc(100vh - var(--admin-toolbar-height, 58px) - .5rem);
      max-height:calc(100dvh - var(--admin-toolbar-height, 58px) - .5rem);
      overflow:auto; overscroll-behavior:contain; padding:.35rem; gap:.25rem;
      background:var(--paper); border:1px solid var(--line);
      border-radius:.5rem; box-shadow:0 4px 15px #123c3226;
    }
    .mobile-admin-toolbar > details[open] > div > .button {
      min-height:44px; min-width:0; white-space:normal; overflow-wrap:anywhere;
    }
    #mobile-admin-menu[open] > div { left:auto; right:.5rem; }
  </style>
<script id="admin-api-response-script">
    // Preserve HTTP status and structured application errors for existing callers.
    // Never interpret an unreadable successful response as an accepted write.
    const axiomResponseWrites = new WeakMap();
    function axiomApiError(message, uncertain = false, status = 0) {
      return Object.assign(new Error(message), {uncertain, status});
    }
    async function axiomFetch(url, options) {
      const write = !['GET','HEAD'].includes((options?.method || 'GET').toUpperCase());
      try {
        const response = await fetch(url, options);
        axiomResponseWrites.set(response, write);
        return response;
      } catch (error) {
        if (!write && error.name === 'AbortError') throw error;
        throw axiomApiError('Connection interrupted or request timed out.' +
          (write ? ' Request outcome uncertain; check current status before retrying.' : ' Retry the status request.'), write);
      }
    }
    async function axiomResponseJson(response) {
      const write = axiomResponseWrites.get(response) === true;
      const status = response.status || 0;
      const gateway = [502,503,504].includes(status);
      const uncertain = write && (response.ok || status === 408 || status >= 500);
      const suffix = uncertain ? ' Request outcome uncertain; check current status before retrying.' : '';
      let data;
      try { data = await response.json(); }
      catch (_) {
        const message = status === 401 ? 'Administrator session expired. Sign in again.' :
          gateway ? 'Server or gateway unavailable (HTTP ' + status + ').' :
          'Server returned an empty, malformed or non-JSON response (HTTP ' + status + ').';
        throw axiomApiError(message + suffix, uncertain, status);
      }
      if (!data || typeof data !== 'object' || Array.isArray(data))
        throw axiomApiError('Server returned an invalid API response (HTTP ' + status + ').' + suffix, uncertain, status);
      // A structured publisher failure is not the same as a proxy HTML error.
      // Keep the application's message, but flag server-side write failures
      // as ambiguous where the response cannot establish the mutation outcome.
      if (!response.ok && write && status >= 500)
        throw axiomApiError((typeof data.error === 'string' && data.error ? data.error :
          'Server request failed (HTTP ' + status + ').') + suffix, true, status);
      return data;
    }
  </script>
</head>
<body>
  <a class="skip" href="#main-content">Skip to administration</a>
  {% set header_state = header_updates|default({"revision": none, "available_updates": 0, "rows": [], "header": {"label": "", "count": 0, "detail": "", "active": 0, "ready": 0, "attention": 0}}) %}
  {% set header = header_state.header %}
  {% set header_label = (header.label ~ " (" ~ header.count ~ ")" ~ (" · " ~ header.detail if header.detail else "")) if header.count else "Update activity" %}
  <header class="site-header">
    <a class="brand" href="/">← {{ product_name }}</a>
    <span class="brand">Admin</span>
    <button class="button" data-header-updates type="button"{% if not header_state.rows %} hidden{% endif %} aria-haspopup="dialog" aria-label="{{ header_label }}"><span data-header-update-label>{{ header.label }}</span> <span data-header-update-count>{{ "(" ~ header.count ~ ")" if header.count else "" }}</span><span data-header-update-detail>{{ "· " ~ header.detail if header.detail else "" }}</span></button>
    <button id="admin-logout" class="button" type="button"{% if not session_csrf_token %} hidden{% endif %}>Sign out</button>
  </header>
  <dialog id="update-dialog" aria-labelledby="update-dialog-title"><div>
    <header><h2 id="update-dialog-title">Available updates</h2><button class="button" type="button" data-update-dialog-close aria-label="Close updates">×</button></header>
    <p id="update-dialog-status" role="status">Loading update status…</p><p id="update-dialog-feedback" role="status"></p>
    <div class="source-actions"><button class="button" type="button" data-update-select-all>Select all</button><button class="button" type="button" data-update-select-none>Deselect all</button></div>
    <ul id="update-dialog-list"></ul>
    <div class="dialog-actions"><button class="button" type="button" data-update-download disabled>Download selected</button><button class="button" type="button" data-update-publish disabled>Publish selected</button><a class="button" href="/admin/updates">Full update review</a></div>
  </div></dialog>
  <main id="main-content"{% if page == "sources" %} class="sources-admin"{% endif %}>
    {% set available_updates = (catalog|default({})).available_updates|default(0) %}
    <nav class="admin-nav" aria-label="Administration"><a class="button" href="/admin/sources"{% if page == "sources" %} aria-current="page"{% endif %}>Sources</a><a class="button" href="/admin/updates"{% if page == "updates" %} aria-current="page"{% endif %}>Updates</a><a class="button" href="/admin/appearance"{% if page == "appearance" %} aria-current="page"{% endif %}>Appearance</a><a class="button" href="/admin/activity"{% if page == "activity" %} aria-current="page"{% endif %}>Activity</a><a class="button" href="/admin/settings"{% if page == "settings" %} aria-current="page"{% endif %}>Settings</a></nav>
    <nav class="mobile-admin-toolbar" aria-label="Administration tools">
      <a href="/" class="brand desktop-library-link">{{ product_name }}</a>
      <details id="mobile-admin-navigation"><summary class="button">{{ page|capitalize }} ▾</summary><div>
        <a class="button" href="/">Back to library</a>
        {% for section in ['sources', 'updates', 'activity', 'appearance', 'settings'] %}
        <a class="button" href="/admin/{{ section }}"{% if section == page %} aria-current="page"{% endif %}>{{ section|capitalize }}</a>
        {% endfor %}
      </div></details>
      {% if page == "sources" %}
      <button type="button" class="button" id="mobile-search-toggle" aria-label="Search sources" aria-controls="mobile-source-search" aria-expanded="false"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="10" cy="10" r="6"/><path d="m15 15 6 6"/></svg></button>
      <span id="mobile-filter-control"></span>
      <span id="mobile-add-control"></span>
      {% endif %}
      <button class="button" data-header-updates type="button"{% if not header_state.rows %} hidden{% endif %} aria-haspopup="dialog" aria-label="{{ header_label }}"><span data-header-update-label>{{ header.label }}</span> <span data-header-update-count>{{ "(" ~ header.count ~ ")" if header.count else "" }}</span><span data-header-update-detail>{{ "· " ~ header.detail if header.detail else "" }}</span></button>
      <details id="mobile-admin-menu"{% if page != "sources" and not session_csrf_token %} hidden{% endif %}>
        <summary class="button" aria-label="More admin tools">⋯</summary>
        <div id="mobile-admin-tools">
          {% if page == "sources" %}
          <button type="button" class="button" id="mobile-reorder" aria-pressed="false">Reorder sources</button>
          {% endif %}
        </div>
      </details>
      {% if page == "sources" %}<div id="mobile-source-search" hidden></div>{% endif %}
    </nav>
    {% if page == "settings" %}
    <h1>Settings</h1>
    <section class="settings-panel" aria-labelledby="library-overview-title">
      <h2 id="library-overview-title">Library overview</h2>
      <dl class="storage-status">
        <dt>Installed library size</dt><dd id="overview-size">—</dd>
        <dt>Total sources</dt><dd id="overview-total">—</dd>
        <dt>Installed sources</dt><dd id="overview-installed">—</dd>
        <dt>Publication enabled</dt><dd id="overview-enabled">—</dd>
        <dt>Publication disabled</dt><dd id="overview-disabled">—</dd>
        <dt>Running revision</dt><dd><code id="overview-revision">—</code></dd>
      </dl>
      <p id="overview-feedback" role="status"></p>
    </section>
    <section class="settings-panel" aria-labelledby="update-schedule-title">
      <h2 id="update-schedule-title">Update check schedule</h2>
      <form id="update-schedule-form">
        <fieldset disabled>
          <label for="update-interval">Check every (days)</label>
          <input id="update-interval" type="number" min="1" max="365" step="1" required>
          <label for="update-start">Preferred start time</label>
          <input id="update-start" type="time" required>
          <p>Time zone <strong id="update-time-zone"></strong></p>
          <p>Next scheduled run <strong id="update-next-run"></strong></p>
          <button class="button" type="submit">Save update schedule</button>
        </fieldset>
      </form>
      <p id="update-schedule-feedback" role="status"></p>
      <h3>Unattended source updates</h3>
      <p>Pause new unattended downloads without changing metadata checks or manual actions. Transfers already started can finish and activate, even after the maintenance window closes.</p>
      <button type="button" class="button" id="automatic-update-pause" disabled>Loading pause status…</button>
      <p id="automatic-update-feedback" role="status"></p>
    </section>
    <section class="settings-panel" id="storage-settings" aria-labelledby="storage-title">
      <h2 id="storage-title">Storage preferences</h2>
      <p>Choose an existing directory on the server. For network or removable storage, require the expected mount so a missing drive cannot redirect downloads to the operating system disk.</p>
      <form id="storage-form">
        <fieldset id="storage-fields" disabled>
          <label for="storage-root">Storage root</label>
          <input id="storage-root" type="text" placeholder="/path/to/library" autocomplete="off" required>
          <label for="storage-mode">Storage type</label>
          <select id="storage-mode"><option value="local">Local directory (no required mount)</option><option value="mounted">Require a specific mounted filesystem</option></select>
          <div id="mount-fields" hidden>
            <label for="storage-mount">Expected mount target</label>
            <input id="storage-mount" type="text" placeholder="/path/to/mount" autocomplete="off">
            <label for="storage-source">Expected mount source</label>
            <input id="storage-source" type="text" placeholder="server:/export or device source" autocomplete="off">
          </div>
          <label for="minimum-free">Minimum available bytes (optional; 0 uses content size)</label>
          <input id="minimum-free" type="number" min="0" max="9007199254740991" step="1" value="0">
          <div class="settings-actions">
            <button class="button" type="submit">Save and validate</button>
            <button class="button" type="button" id="storage-refresh">Reload saved settings</button>
          </div>
        </fieldset>
      </form>
      <p id="storage-feedback" role="status" aria-live="polite">Loading storage preferences…</p>
      <h3>Saved storage status</h3>
      <dl id="storage-status" class="storage-status" aria-live="polite">
        <dt>Readiness</dt><dd id="status-ready">Not checked</dd>
        <dt>Configured root</dt><dd id="status-root">—</dd>
        <dt>Detected mount</dt><dd id="status-mount">—</dd>
        <dt>Filesystem / source</dt><dd id="status-source">—</dd>
        <dt>Total capacity</dt><dd id="status-total">—</dd>
        <dt>Available capacity</dt><dd id="status-free">—</dd>
        <dt>Failed check</dt><dd id="status-failure">—</dd>
        <dt>Write readiness (advisory)</dt><dd id="status-write">—</dd>
        <dt>Staging directory</dt><dd id="status-staging">—</dd>
        <dt>Verified library directory</dt><dd id="status-library">—</dd>
      </dl>
      <p>Readiness is advisory. Saving settings does not move or create content. Acquisitions remain disabled until safe download and recovery support is implemented.</p>
    </section>
    {% if password_change_enabled %}
    <section class="settings-panel" id="admin-password" aria-labelledby="password-title">
      <h2 id="password-title">Change administrator password</h2>
      <p>Choose a unique password of 8–256 printable non-space ASCII characters. Changing it immediately invalidates the old password. On this HTTP development site, credentials are not encrypted in transit.</p>
      <form id="password-form">
        <fieldset id="password-fields">
          <label for="current-password">Current password</label>
          <input id="current-password" type="password" autocomplete="current-password" required maxlength="256">
          <label for="new-password">New password</label>
          <input id="new-password" type="password" autocomplete="new-password" required minlength="8" maxlength="256">
          <label for="confirm-password">Confirm new password</label>
          <input id="confirm-password" type="password" autocomplete="new-password" required minlength="8" maxlength="256">
          <div class="settings-actions"><button class="button" type="submit">Change password</button></div>
        </fieldset>
      </form>
      <p id="password-feedback" role="status" aria-live="polite"></p>
    </section>
    {% endif %}
    {% elif page == "organization" %}
    <a class="button" href="/admin/sources">← Sources</a>
    <h1>Manage organization</h1>
    <section class="group-panel" id="grouping-management" aria-label="Library organization">
      <select id="manage-kind" hidden aria-label="Organization type"><option value="categories">Categories</option><option value="collections">Collections</option><option value="tags">Tags</option></select>
      <div class="source-actions organization-tabs" role="tablist" aria-label="Organization type">
        <button class="button" type="button" role="tab" aria-selected="true" data-manage-kind="categories">Categories</button>
        <button class="button" type="button" role="tab" aria-selected="false" data-manage-kind="collections">Collections</button>
        <button class="button" type="button" role="tab" aria-selected="false" data-manage-kind="tags">Tags</button>
      </div>
      <p id="manage-feedback" role="status" aria-live="polite"></p>
      <div id="manage-index">
        <p id="manage-description" class="source-note"></p>
        <div class="editor-grid">
          <div><label for="manage-search">Search</label><input id="manage-search" type="search"></div>
          <div><label for="manage-new">New name</label><div class="source-actions"><input id="manage-new" maxlength="100">
          <button class="button primary-action" id="manage-create" type="button">Add</button></div></div>
        </div>
        <div id="manage-list"></div>
        <details><summary>Starter categories and tags</summary><p class="source-note">Restore missing predefined entries without changing current memberships.</p><button class="button" id="manage-defaults" type="button">Add missing starter categories and tags</button></details>
      </div>
      <section id="manage-members" hidden aria-labelledby="manage-members-title" style="margin-top:1rem">
        <div class="source-actions"><h2 id="manage-members-title"></h2><button class="button" id="manage-members-close" type="button">Close</button></div>
        <p class="source-note">Drag or use arrows to transfer sources. Select several to transfer together. Removing membership does not delete or unpublish content.</p>
        <div class="membership-panes">
          <section aria-labelledby="available-members-title">
            <h3 id="available-members-title">Available sources</h3>
            <label for="available-member-search">Search available sources</label>
            <input id="available-member-search" type="search">
            <button class="button" id="add-selected-members" type="button">Add selected →</button>
            <div id="available-members" class="membership-list"></div>
          </section>
          <section aria-labelledby="included-members-title">
            <h3 id="included-members-title">Current members</h3>
            <label for="included-member-search">Search current members</label>
            <input id="included-member-search" type="search">
            <button class="button" id="remove-selected-members" type="button">← Remove selected</button>
            <div id="included-members" class="membership-list"></div>
          </section>
        </div>
      </section>
      <style>
        .organization-tabs [aria-selected=true] {background:var(--green);color:white}
        .organization-row {display:flex;align-items:center;gap:.5rem;flex-wrap:wrap;padding:.5rem 0;border-bottom:1px solid var(--line)}
        .organization-row .organization-name {flex:1;min-width:10rem;overflow-wrap:anywhere;text-align:left}
        .organization-row .button {padding:.35rem .65rem}
        .organization-row .organization-count {color:var(--muted);font-size:.85rem}
        #manage-list {margin:.75rem 0}
        #manage-index input {min-width:0;max-width:100%;box-sizing:border-box}
        .membership-grip {cursor:grab;touch-action:none;color:var(--muted);font-size:1.2rem}
        .membership-panes {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1rem}
        .membership-panes>section {min-width:0;padding:.75rem;border:1px solid #cbdad2;border-radius:.6rem}
        .membership-panes input[type=search] {display:block;width:100%;box-sizing:border-box;margin:.3rem 0}
        .membership-list {min-height:4rem;max-height:28rem;overflow:auto;margin-top:.5rem}
        .membership-row {display:flex;align-items:center;gap:.3rem;padding:.35rem;border-bottom:1px solid #cbdad2}
        .membership-row label {flex:1;min-width:0;overflow-wrap:anywhere}
        .membership-row .button {padding:.35rem .5rem}
        .membership-list.member-drop {outline:2px solid currentColor;outline-offset:-2px}
        @media(max-width:640px){.membership-panes{grid-template-columns:minmax(0,1fr)}}
      </style>
    </section>
    <script>
    (() => {
      const groups = {{ catalog.groups|default([])|tojson }};
      const revision = {{ catalog.revision|tojson }};
      const kind = document.getElementById('manage-kind');
      const search = document.getElementById('manage-search');
      const name = document.getElementById('manage-new');
      const list = document.getElementById('manage-list');
      const feedback = document.getElementById('manage-feedback');
      const panel = document.getElementById('grouping-management');
      let busy = false;
      const sources = {{ catalog.sources|default([])|tojson }};
      const editor = document.getElementById('manage-members');
      const available = document.getElementById('available-members');
      const included = document.getElementById('included-members');
      const availableSearch = document.getElementById('available-member-search');
      const includedSearch = document.getElementById('included-member-search');
      let selectedGroup = '';
      let editingGroup = '';
      let dragging = null;
      let pointerDrag = null;
      const tabs = [...panel.querySelectorAll('[data-manage-kind]')];
      const indexPanel = document.getElementById('manage-index');
      try { selectedGroup = sessionStorage.getItem('axiom-member-group') || ''; } catch (_) {}
      try { kind.value = sessionStorage.getItem('axiom-group-kind') || 'categories'; } catch (_) {}
      if (!kind.value) kind.value = 'categories';
      {% include 'artwork-upload.js.j2' %}
      async function mutate(payload) {
        if (busy) return;
        busy = true;
        panel.querySelectorAll('button,input,select').forEach(e => e.disabled = true);
        try {
          const response = await axiomFetch('/api/groups',{method:'POST',headers:{...((typeof window !== 'undefined' && window.axiomCsrfHeaders?.()) || {}),'Content-Type':'application/json'},body:JSON.stringify({...payload,revision})});
          const result = await axiomResponseJson(response);
          if (!response.ok) throw new Error(result.error || 'Grouping update failed');
          try {
            sessionStorage.setItem('axiom-group-kind',kind.value);
            sessionStorage.setItem('axiom-member-group',selectedGroup);
          } catch (_) {}
          location.reload();
        } catch (error) {
          feedback.textContent = error.message;
          busy = false;
          panel.querySelectorAll('button,input,select').forEach(e => e.disabled = false);
        }
      }
      function render() {
        tabs.forEach(tab => {
          tab.setAttribute('aria-selected',String(tab.dataset.manageKind === kind.value));
          tab.tabIndex = tab.dataset.manageKind === kind.value ? 0 : -1;
        });
        document.getElementById('manage-description').textContent = {
          categories:'Broad subject classifications.',
          collections:'Curated sets of related sources.',
          tags:'Keywords for filtering and discovery.'
        }[kind.value];
        document.getElementById('manage-create').textContent = 'Add ' + {
          categories:'category',collections:'collection',tags:'tag'
        }[kind.value];
        list.replaceChildren();
        const matches = groups.filter(g => g.kind === kind.value && g.name.toLowerCase().includes(search.value.toLowerCase())).sort((a,b)=>a.name.localeCompare(b.name));
        if (!matches.length) list.textContent = 'No matching entries.';
        for (const group of matches) {
          const row = document.createElement('div'); row.className = 'organization-row';
          row.dataset.organizationId = group.group_id;
          const count = document.createElement('span'); count.className='organization-count';
          count.textContent = group.source_ids.length + ' sources';
          function action(text, callback, aria) {
            const button = document.createElement('button');
            button.className='button'; button.type='button'; button.textContent=text; button.onclick=callback;
            if (aria) button.setAttribute('aria-label',aria);
            return button;
          }
          if (editingGroup === group.group_id) {
            const field = document.createElement('input');
            field.value = group.name; field.maxLength = 100;
            field.setAttribute('aria-label','Name of ' + group.name);
            row.append(field, action('Save', () => mutate({operation:'rename',kind:group.kind,group_id:group.group_id,name:field.value.trim()})),
              action('Cancel', () => { editingGroup=''; render(); }));
          } else {
            const members = action(group.name,() => {
              selectedGroup = group.group_id;
              availableSearch.value = includedSearch.value = '';
              renderMembers();
              editor.scrollIntoView({block:'nearest'});
            },'Manage members of '+group.name);
            members.classList.add('organization-name');
            const rename = action('Rename',() => { editingGroup=group.group_id; render(); list.querySelector('input')?.focus(); },'Rename '+group.name);
            const remove = action('Delete',() => {
              if (window.confirm('Delete ' + group.name + ' and its ' + group.source_ids.length + ' source assignments? Sources and files will remain.'))
                mutate({operation:'delete',kind:group.kind,group_id:group.group_id});
            },'Delete '+group.name);
            row.append(members,count,rename);
            if (group.kind !== 'tags') {
              const artwork = document.createElement('input');
              artwork.type = 'file';
              artwork.accept = 'image/png,image/jpeg,image/webp';
              artwork.hidden = true;
              const setIcon = icon_png => mutate({operation:'set-icon',kind:group.kind,group_id:group.group_id,icon_png});
              artwork.addEventListener('change', async () => {
                const file = artwork.files[0];
                if (!file) return;
                try {
                  const encoded = await encodeArtwork(file);
                  if (artwork.isConnected) await setIcon(encoded);
                } catch (error) {
                  feedback.textContent = error.message || 'Could not read the artwork.';
                } finally {
                  artwork.value = '';
                }
              });
              row.append(artwork, action('Change artwork', () => artwork.click(), 'Change artwork for '+group.name));
              if (group.icon_png) {
                const preview = document.createElement('img');
                preview.className = 'source-symbol';
                preview.src = 'data:image/png;base64,' + group.icon_png;
                preview.alt = '';
                row.prepend(preview);
                row.append(action('Reset artwork', () => setIcon(''), 'Reset artwork for '+group.name));
              }
            }
            row.append(remove);
          }
          list.append(row);
        }
      }
      document.getElementById('manage-create').onclick = () => {
        const value = name.value.trim();
        if (!value) { feedback.textContent = 'Enter a name.'; return; }
        const base = value.normalize('NFKD').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'').slice(0,50).replace(/-$/,'') || 'group';
        const used = new Set(groups.filter(g => g.kind === kind.value).map(g => g.group_id));
        let id = base;
        for (let n=2;used.has(id);n++) id = base+'-'+n;
        mutate({operation:'create',kind:kind.value,group_id:id,name:value});
      };
      document.getElementById('manage-defaults').onclick = () => {
        if (window.confirm('Add missing starter categories and tags? Existing groups and memberships are preserved. Previously deleted defaults may be restored.'))
          mutate({operation:'merge-defaults',kind:'categories',group_id:'defaults'});
      };
      const activeGroup = () => groups.find(g => g.kind === kind.value && g.group_id === selectedGroup);
      function changeMembers(operation, ids) {
        const group = activeGroup();
        if (group && ids.length) mutate({operation,kind:group.kind,group_id:group.group_id,source_ids:ids});
      }
      function moveMember(id, target) {
        const group = activeGroup();
        if (!group || id === target || !group.source_ids.includes(id) || !group.source_ids.includes(target)) return;
        const ids = group.source_ids.slice();
        const index = ids.indexOf(target);
        ids.splice(ids.indexOf(id),1);
        ids.splice(index,0,id);
        changeMembers('reorder-members',ids);
      }
      function renderMembers() {
        const group = activeGroup();
        editor.hidden = !group;
        indexPanel.hidden = !!group;
        if (!group) return;
        document.getElementById('manage-members-title').textContent = group.name + ' · ' + group.source_ids.length + ' sources';
        const records = new Map(sources.map(s => [s.source_id,s]));
        const memberSet = new Set(group.source_ids);
        function renderPane(pane, ids, query, isMember) {
          pane.replaceChildren();
          for (const id of ids) {
            const source = records.get(id);
            if (!source || !source.profile.title.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase())) continue;
            const title = source.profile.title;
            const row = document.createElement('div');
            row.className = 'membership-row';
            row.dataset.memberId = id;
            row.draggable = true;
            const label = document.createElement('label');
            const select = document.createElement('input');
            select.type = 'checkbox'; select.value = id;
            select.setAttribute('aria-label','Select ' + title);
            label.append(select,document.createTextNode(' ' + title));
            const grip = document.createElement('span');
            grip.className='membership-grip'; grip.textContent='⠿'; grip.setAttribute('aria-hidden','true');
            row.append(grip,label);
            grip.addEventListener('pointerdown',event => {
              if (busy || !event.isPrimary || event.button !== 0) return;
              grip.setPointerCapture(event.pointerId);
              pointerDrag={pointer:event.pointerId,id,target:null,pane:null};
            });
            grip.addEventListener('pointermove',event => {
              if (pointerDrag?.pointer !== event.pointerId) return;
              pointerDrag.pane?.classList.remove('member-drop');
              const element = document.elementFromPoint(event.clientX,event.clientY);
              pointerDrag.pane=element?.closest('.membership-list') || null;
              pointerDrag.target=element?.closest('[data-member-id]')?.dataset.memberId;
              pointerDrag.pane?.classList.add('member-drop');
            });
            grip.addEventListener('pointerup',event => {
              if (pointerDrag?.pointer !== event.pointerId) return;
              const drop=pointerDrag;
              pointerDrag=null; drop.pane?.classList.remove('member-drop');
              if (!drop.pane) return;
              const targetMember=drop.pane === included;
              if (targetMember !== isMember) changeMembers(targetMember?'add-members':'remove-members',[id]);
              else if (targetMember) moveMember(id,drop.target);
            });
            grip.addEventListener('lostpointercapture',() => { pointerDrag?.pane?.classList.remove('member-drop'); pointerDrag=null; });
            function action(text, description, callback, disabled = false) {
              const button = document.createElement('button');
              button.type = 'button'; button.className = 'button'; button.textContent = text;
              button.setAttribute('aria-label',description); button.onclick = callback; button.disabled = disabled;
              row.append(button);
            }
            action(isMember ? '←' : '→',(isMember ? 'Remove ' : 'Add ') + title,
              () => changeMembers(isMember ? 'remove-members' : 'add-members',[id]));
            if (isMember) {
              const index = group.source_ids.indexOf(id);
              action('↑','Move ' + title + ' up',() => moveMember(id,group.source_ids[index-1]),index === 0);
              action('↓','Move ' + title + ' down',() => moveMember(id,group.source_ids[index+1]),index === group.source_ids.length-1);
            }
            row.addEventListener('dragstart',event => {
              dragging = id; event.dataTransfer.setData('text/plain',id); event.dataTransfer.effectAllowed = 'move';
            });
            row.addEventListener('dragend',() => { dragging = null; available.classList.remove('member-drop'); included.classList.remove('member-drop'); });
            pane.append(row);
          }
          if (!pane.children.length) pane.textContent = 'No matching sources.';
        }
        renderPane(available,sources.filter(s => !memberSet.has(s.source_id)).sort((a,b) => a.profile.title.localeCompare(b.profile.title)).map(s => s.source_id),availableSearch.value,false);
        renderPane(included,group.source_ids,includedSearch.value,true);
      }
      for (const [pane,isMember] of [[available,false],[included,true]]) {
        pane.addEventListener('dragover',event => {
          if (!dragging || busy) return;
          event.preventDefault(); event.dataTransfer.dropEffect = 'move'; pane.classList.add('member-drop');
        });
        pane.addEventListener('dragleave',event => { if (!pane.contains(event.relatedTarget)) pane.classList.remove('member-drop'); });
        pane.addEventListener('drop',event => {
          event.preventDefault(); pane.classList.remove('member-drop');
          const id = dragging; dragging = null;
          const group = activeGroup();
          if (!group || !id) return;
          const already = group.source_ids.includes(id);
          if (isMember !== already) changeMembers(isMember ? 'add-members' : 'remove-members',[id]);
          else if (isMember) moveMember(id,event.target.closest('[data-member-id]')?.dataset.memberId);
        });
      }
      function selected(pane) { return Array.from(pane.querySelectorAll('input:checked'),input => input.value); }
      document.getElementById('add-selected-members').onclick = () => changeMembers('add-members',selected(available));
      document.getElementById('remove-selected-members').onclick = () => changeMembers('remove-members',selected(included));
      document.getElementById('manage-members-close').onclick = () => {
        selectedGroup = '';
        try { sessionStorage.removeItem('axiom-member-group'); } catch (_) {}
        renderMembers();
      };
      availableSearch.addEventListener('input',renderMembers);
      includedSearch.addEventListener('input',renderMembers);
      function selectKind(value) {
        kind.value=value; selectedGroup=''; editingGroup=''; search.value=''; name.value='';
        try { sessionStorage.setItem('axiom-group-kind',value); sessionStorage.removeItem('axiom-member-group'); } catch (_) {}
        render(); renderMembers();
      }
      tabs.forEach((tab,index) => {
        tab.addEventListener('click',() => selectKind(tab.dataset.manageKind));
        tab.addEventListener('keydown',event => {
          if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
          event.preventDefault();
          const next=event.key==='Home'?0:event.key==='End'?tabs.length-1:(index+(event.key==='ArrowLeft'?-1:1)+tabs.length)%tabs.length;
          selectKind(tabs[next].dataset.manageKind); tabs[next].focus();
        });
      });
      kind.addEventListener('change',() => selectKind(kind.value));
      search.addEventListener('input',render); render(); renderMembers();
    })();
    </script>
    {% elif page == "appearance" %}
    <h1>Library appearance</h1>
    <p>Configure the public homepage without changing source memberships.</p>
    <section class="group-panel" aria-labelledby="library-layout-title">
      <h2 id="library-layout-title">Homepage layout</h2>
      <form id="library-layout">
        <div class="editor-grid">
          <div><label for="layout-group-by">Display homepage as</label>
          <select id="layout-group-by"><option value="sources">Sources</option><option value="collections">Collections</option><option value="categories">Categories</option><option value="tags">Tags</option></select></div>
          <div><label for="layout-sort">Sort by</label>
          <select id="layout-sort"><option value="alphabetical">Alphabetical</option><option value="date-added">Date added (newest first)</option><option value="custom">Custom order</option></select></div>
        </div>
        <details id="layout-standalone" hidden><summary>Include individual sources <span id="layout-standalone-count"></span></summary>
          <p class="source-note">Select individual sources to display alongside groups, even when they already belong to a group. Select all and Deselect all apply to every source, including those hidden by search.</p>
          <label for="layout-standalone-search">Search sources</label><input id="layout-standalone-search" type="search">
          <div class="source-actions" style="margin-top:.5rem;flex-wrap:wrap">
            <button class="button" type="button" id="layout-standalone-all">Select all</button>
            <button class="button" type="button" id="layout-standalone-none">Deselect all</button>
          </div>
          <div id="layout-standalone-list"></div>
        </details>
        <section id="layout-order-panel" aria-labelledby="layout-order-title">
          <h3 id="layout-order-title">Custom order</h3>
          <p id="layout-order-note" class="source-note"></p>
          <ol id="layout-sources" class="layout-rows"></ol>
        </section>
        <section aria-labelledby="layout-preview-title">
          <h3 id="layout-preview-title">Homepage preview</h3>
          <p class="source-note">Only currently published sources and groups with published members appear here.</p>
          <div class="layout-preview" id="layout-preview"></div>
        </section>
        <div class="source-actions" style="margin-top:1rem">
          <button class="button primary-action" type="submit">Save library layout</button>
          <button class="button" id="layout-reset" type="button">Reset appearance to default</button>
        </div>
        <p id="layout-feedback" role="status"></p>
      </form>
    </section>
    <style>
      #layout-standalone {margin:.75rem 0}
      #layout-standalone-list {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,14rem),1fr));gap:.35rem;max-height:16rem;overflow:auto;margin:.5rem 0}
      #layout-standalone-list label {overflow-wrap:anywhere}
      .layout-rows {list-style:none;padding:0;display:grid;gap:.4rem}
      .layout-rows li {display:flex;align-items:center;gap:.5rem;padding:.5rem;border:1px solid #cbdad2;border-radius:.5rem}
      .layout-rows li>span:first-child {flex:1;overflow-wrap:anywhere;min-width:0}
      .layout-rows li .button {padding:.35rem .6rem}
      .layout-rows li .layout-grip {cursor:grab;font-size:1.3rem;touch-action:none}
      .layout-rows li.layout-target {outline:2px solid currentColor}
      .layout-preview {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,14rem),1fr));gap:.6rem}
      .layout-tile {padding:.8rem;border:1px solid #cbdad2;border-radius:.7rem;min-width:0;overflow-wrap:anywhere}
      .layout-tile span {display:block}
    </style>
    <script>
    (() => {
      const form = document.getElementById('library-layout');
      const list = document.getElementById('layout-sources');
      const modeSelect = document.getElementById('layout-group-by');
      const sortSelect = document.getElementById('layout-sort');
      const standalonePanel = document.getElementById('layout-standalone');
      const standaloneList = document.getElementById('layout-standalone-list');
      const standaloneSearch = document.getElementById('layout-standalone-search');
      const standaloneAll = document.getElementById('layout-standalone-all');
      const standaloneNone = document.getElementById('layout-standalone-none');
      const preview = document.getElementById('layout-preview');
      const feedback = document.getElementById('layout-feedback');
      const layout = {{ catalog.library_layout|default({})|tojson }};
      const revision = {{ catalog.revision|tojson }};
      const records = {{ catalog.sources|default([])|tojson }};
      const groups = {{ catalog.groups|default([])|tojson }};
      const dates = {{ catalog.added_at|default({})|tojson }};
      const initialOrder = {{ catalog.library_order|default([])|tojson }};
      const sourceIds = new Set(records.map(r => r.source_id));
      const published = new Set(records.filter(r => r.publication_filter === 'published').map(r => r.source_id));
      let sourceOrder = [...new Set([...(layout.source_order || []), ...initialOrder, ...sourceIds])].filter(id => sourceIds.has(id));
      const homepage = layout.homepage || {mode:layout.group_by && layout.group_by !== 'none' ? layout.group_by : 'sources', modes:{}};
      let saving = false;
      let dragging = null;
      function config() {
        const mode = homepage.mode;
        if (!homepage.modes[mode]) {
          const assigned = new Set(groups.filter(g => g.kind === mode).flatMap(g => g.source_ids));
          homepage.modes[mode] = mode === 'sources' ? {sort:'custom'} :
            {sort:'custom',standalone:records.filter(r => !assigned.has(r.source_id)).map(r => r.source_id),order:[]};
        }
        return homepage.modes[mode];
      }
      function alpha(a,b) {
        const x = a.name.toLowerCase(), y = b.name.toLowerCase();
        return x < y ? -1 : x > y ? 1 : a.key < b.key ? -1 : a.key > b.key ? 1 : 0;
      }
      function entries() {
        const mode = homepage.mode, cfg = config();
        let items = records.flatMap((r,i) => mode === 'sources' || cfg.standalone.includes(r.source_id) ?
          [{key:'source:'+r.source_id, id:r.source_id, name:r.profile.title, type:'source', insertion:i,
            stamp:dates['source:'+r.source_id], visible:published.has(r.source_id)}] : []);
        if (mode !== 'sources') groups.forEach((g,i) => {
          if (g.kind !== mode) return;
          const count = g.source_ids.filter(id => published.has(id)).length;
          items.push({key:'group:'+g.group_id,id:g.group_id,name:g.name,type:'group',insertion:i,
            stamp:dates[mode+':'+g.group_id],visible:count > 0,count});
        });
        if (mode !== 'sources') {
          const keys = new Set(items.map(i => i.key));
          cfg.order = [...new Set([...cfg.order.filter(key => keys.has(key)), ...items.slice().sort(alpha).map(i => i.key)])];
        }
        if (cfg.sort === 'alphabetical') return items.sort(alpha);
        if (cfg.sort === 'date-added') return items.sort((a,b) =>
          (Date.parse(b.stamp || '') || -Infinity) - (Date.parse(a.stamp || '') || -Infinity) ||
          b.insertion-a.insertion || alpha(a,b));
        const order = mode === 'sources' ? sourceOrder.map(id => 'source:'+id) : cfg.order;
        const ranks = new Map(order.map((key,i) => [key,i]));
        return items.sort((a,b) => (ranks.get(a.key) ?? order.length)-(ranks.get(b.key) ?? order.length) || alpha(a,b));
      }
      function renderStandalone() {
        standalonePanel.hidden = homepage.mode === 'sources';
        standaloneList.replaceChildren();
        if (standalonePanel.hidden) return;
        const cfg = config();
        document.getElementById('layout-standalone-count').textContent = '(' + cfg.standalone.length + ')';
        standaloneAll.disabled = records.every(r => cfg.standalone.includes(r.source_id));
        standaloneNone.disabled = cfg.standalone.length === 0;
        const query = standaloneSearch.value.trim().toLowerCase();
        for (const record of records.filter(r => r.profile.title.toLowerCase().includes(query)).sort((a,b) => a.profile.title.localeCompare(b.profile.title))) {
          const label = document.createElement('label');
          const box = document.createElement('input');
          box.type = 'checkbox'; box.checked = cfg.standalone.includes(record.source_id);
          box.addEventListener('change', () => {
            if (box.checked) cfg.standalone.push(record.source_id);
            else cfg.standalone = cfg.standalone.filter(id => id !== record.source_id);
            renderStandalone(); renderOrder();
          });
          label.append(box,document.createTextNode(' ' + record.profile.title));
          standaloneList.append(label);
        }
      }
      function move(key,target,direction) {
        const cfg = config();
        if (saving || cfg.sort !== 'custom' || !target || key === target) return;
        const order = homepage.mode === 'sources' ? sourceOrder : cfg.order;
        if (homepage.mode === 'sources') { key = key.slice(7); target = target.slice(7); }
        const from = order.indexOf(key), to = order.indexOf(target);
        if (from < 0 || to < 0) return;
        order.splice(from,1); order.splice(to,0,key);
        renderOrder();
        if (direction) {
          const actual = homepage.mode === 'sources' ? 'source:'+key : key;
          const row = [...list.children].find(r => r.dataset.layoutKey === actual);
          const button = row?.querySelector('[data-layout-move="' + direction + '"]');
          (button?.disabled ? row.querySelector('[data-layout-move]:not(:disabled)') : button)?.focus();
        }
        feedback.textContent = 'Order changed. Save to apply.';
      }
      function renderOrder() {
        const cfg = config(), items = entries();
        document.getElementById('layout-order-panel').hidden = cfg.sort !== 'custom';
        document.getElementById('layout-order-note').textContent = homepage.mode === 'sources' ?
          'This is the same custom order used on the Sources page.' : 'Arrange groups and individual sources together. Each mode keeps its own order.';
        list.replaceChildren();
        items.forEach((item,index) => {
          const row = document.createElement('li'); row.dataset.layoutKey = item.key;
          if (item.type === 'source') row.dataset.layoutSource = item.id;
          const title = document.createElement('span'); title.textContent = item.name;
          if (!item.visible) { const note = document.createElement('small'); note.className='source-note'; note.textContent=' · not currently visible'; title.append(note); }
          const grip = document.createElement('span'); grip.className='layout-grip'; grip.textContent='⠿'; grip.setAttribute('aria-hidden','true');
          row.append(title,grip);
          for (const direction of [-1,1]) {
            const button = document.createElement('button'); button.type='button'; button.className='button';
            button.dataset.layoutMove=String(direction); button.textContent=direction < 0 ? '↑' : '↓';
            button.setAttribute('aria-label','Move ' + item.name + (direction < 0 ? ' up' : ' down'));
            button.disabled = !items[index+direction];
            button.onclick = () => move(item.key,items[index+direction]?.key,direction);
            row.append(button);
          }
          grip.addEventListener('pointerdown',event => {
            if (saving || !event.isPrimary || event.button !== 0) return;
            grip.setPointerCapture(event.pointerId); dragging={pointer:event.pointerId,key:item.key,target:null};
          });
          grip.addEventListener('pointermove',event => {
            if (dragging?.pointer !== event.pointerId) return;
            dragging.target?.classList.remove('layout-target');
            const target = document.elementFromPoint(event.clientX,event.clientY)?.closest('[data-layout-key]');
            dragging.target = target && list.contains(target) ? target : null;
            dragging.target?.classList.add('layout-target');
          });
          grip.addEventListener('pointerup',event => {
            if (dragging?.pointer !== event.pointerId) return;
            const target = dragging.target?.dataset.layoutKey;
            dragging.target?.classList.remove('layout-target'); dragging=null;
            move(item.key,target);
          });
          grip.addEventListener('lostpointercapture',() => { dragging?.target?.classList.remove('layout-target'); dragging=null; });
          list.append(row);
        });
        preview.replaceChildren();
        for (const item of items.filter(i => i.visible)) {
          const tile = document.createElement('div'); tile.className='layout-tile'; tile.dataset.previewKey=item.key;
          const title = document.createElement('strong'); title.textContent=item.name;
          const note = document.createElement('span'); note.className='source-note';
          note.textContent=item.type === 'group' ? item.count+' published '+(item.count===1?'source':'sources') : 'Individual source';
          tile.append(title,note); preview.append(tile);
        }
        if (!preview.children.length) preview.textContent='No published entries in this layout.';
      }
      async function save(next) {
        if (saving) return;
        saving = true;
        try {
          const response = await axiomFetch('/api/library-layout', {
            method:'POST', headers:{...(window.axiomCsrfHeaders?.() || {}),'Content-Type':'application/json'},
            body:JSON.stringify({revision,layout:next})
          });
          const result = await axiomResponseJson(response);
          if (!response.ok) throw new Error(result.error || 'Library layout could not be saved.');
          location.reload();
        } catch (error) { feedback.textContent=error.message; saving=false; }
      }
      function render() {
        modeSelect.value = homepage.mode; sortSelect.value = config().sort;
        renderStandalone(); renderOrder();
      }
      modeSelect.addEventListener('change',() => { homepage.mode=modeSelect.value; standaloneSearch.value=''; render(); });
      sortSelect.addEventListener('change',() => { config().sort=sortSelect.value; renderOrder(); });
      standaloneSearch.addEventListener('input',renderStandalone);
      // These controls apply to every source, including those hidden by search.
      function selectStandalone(all) {
        if (saving || homepage.mode === 'sources') return;
        const cfg = config();
        cfg.standalone = all ? records.map(r => r.source_id) : [];
        renderStandalone(); renderOrder();
        feedback.textContent = 'Individual sources changed. Save to apply.';
      }
      standaloneAll.addEventListener('click',() => selectStandalone(true));
      standaloneNone.addEventListener('click',() => selectStandalone(false));
      form.addEventListener('submit',event => {
        event.preventDefault();
        save({group_by:'none',source_order:sourceOrder,preserve_source_order:true,homepage});
      });
      document.getElementById('layout-reset').addEventListener('click',() => save({
        group_by:'none',source_order:sourceOrder,preserve_source_order:true,homepage:{mode:'sources',modes:{sources:{sort:'custom'}}}
      }));
      render();
    })();
    </script>
    {% elif page == "activity" %}
    <h1>Source activity</h1>
    <section class="group-panel">
      <div class="update-filters">
        <label for="activity-source">Source<select id="activity-source" aria-label="Source"><option value="">All sources</option></select></label>
        <label for="activity-action">Action<select id="activity-action" aria-label="Action"><option value="">All actions</option></select></label>
      </div>
      <p id="activity-status" role="status">Loading activity…</p>
      <ul id="activity-list" class="activity-list"></ul>
      <div class="source-actions"><button class="button" id="activity-newest">Newest</button><button class="button" disabled id="activity-older">Older</button></div>
    </section>
    {% elif page == "updates" %}
    <h1>Updates</h1>
    <section class="group-panel" id="update-review" aria-labelledby="update-review-title">
      <h2 id="update-review-title">Source updates</h2>
      <p id="updates-count" role="status">{{ catalog.available_updates|default(0) }} ready for download or publication</p>
      <p id="updates-schedule" class="source-note">Loading update schedule…</p>
      <p><a href="/admin/settings#update-schedule-title">Update schedule settings</a> · <a href="/admin/sources">Show all sources</a></p>
      <div class="source-actions">
        <button class="button" id="check-all-updates" type="button">Check for all updates</button>
        <button class="button" id="updates-pause" type="button" disabled>Loading pause status…</button>
      </div>
      <p id="updates-pause-feedback" class="source-note" role="status"></p>
      <p id="update-sweep-feedback" role="status"></p>
      <details id="update-sweep-details" hidden>
        <summary>Inconclusive publisher checks</summary>
        <p>These checks could not determine whether a newer edition is available.</p>
        <ul id="update-sweep-failures"></ul>
      </details>
      <div class="update-filters">
        <label for="update-filter-state">Status
          <select id="update-filter-state">
            <option value="attention">Needs attention</option>
            <option value="all">All installed sources</option>
            <option value="available">Available</option>
            <option value="active">Queued / downloading</option>
            <option value="staged">Verified / staged</option>
            <option value="applied">Applied</option>
            <option value="failed">Failed / rolled back</option>
            <option value="unknown">Unknown / needs review</option>
            <option value="current">Current</option>
            <option value="disabled">Disabled</option>
          </select>
        </label>
        <label for="update-filter-search">Search sources
          <input id="update-filter-search" type="search" placeholder="Search sources…" maxlength="512">
        </label>
      </div>
      <p><label><input type="checkbox" id="select-all-updates" disabled> Select all eligible visible updates</label></p>
      <div class="source-actions">
        <button class="button" id="download-updates" type="button" disabled>Download updates</button>
        <button class="button" id="publish-updates" type="button" disabled>Publish verified updates</button>
      </div>
      <p id="update-selection-size" role="status"></p>
      <p id="update-batch-feedback" role="status"></p>
      <p id="updates-refresh-feedback" role="status">Loading installed sources…</p>
      <ul id="update-review-list"></ul>
    </section>
    {% else %}
    <h1 class="sources-heading">Manage offline sources</h1>
    <div id="source-overview">
    <div id="desktop-source-count"></div>
    <div class="source-actions" id="update-notice">
      <strong id="update-availability" role="status">{{ "An update is available" if available_updates == 1 else "Updates are available" if available_updates else "" }}</strong>
    </div>
    </div>
    <div id="regular-sources">
    <div id="mobile-source-count"></div>
    <div class="mobile-selection" id="mobile-selection" hidden>
      <button class="button primary-action" type="button" id="mobile-actions-open" aria-expanded="false">Actions</button>
      <button class="button" type="button" id="mobile-selection-done">Done</button>
    </div>
    <dialog class="mobile-sheet" id="mobile-actions-sheet" aria-labelledby="mobile-actions-title">
      <div class="mobile-sheet-header"><h2 id="mobile-actions-title">Actions</h2><form method="dialog"><button class="button">Close</button></form></div>
    </dialog>
    <dialog class="mobile-sheet" id="mobile-filters-sheet" aria-labelledby="mobile-filters-title">
      <div class="mobile-sheet-header"><h2 id="mobile-filters-title">Filters</h2><form method="dialog"><button class="button">Close</button></form></div>
      <button class="button primary-action" type="button" id="mobile-filters-apply">Show sources</button>
    </dialog>
    {% set update_summary = catalog.update_summary|default("") %}
    <p class="source-note" id="source-update-summary" role="status"{% if not update_summary %} hidden{% endif %}>{{ update_summary }}</p>
    <div class="source-search-row">
      <button class="button" type="button" id="source-add">Add Source</button>
      <button class="button" type="button" id="source-guide-open">Content source guide</button>
      <a class="button" id="source-organization" href="/admin/organization">Manage organization</a>
      <div class="source-browse-tools">
        <input id="source-filter-search" type="search" aria-label="Search source names" placeholder="Search sources…" maxlength="512">
        <button class="button source-filter-toggle" type="button" id="source-filter-toggle" aria-label="Filter sources" title="Filter sources" aria-controls="source-filters-panel" aria-expanded="false"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 6h16M7 12h10M10 18h4"/></svg> <span class="source-filter-label">Filters</span><span id="source-filter-active" hidden></span></button>
      </div>
    </div>
    <p class="source-note" id="source-refresh-feedback" role="status" hidden>Source status refresh delayed. Showing the last available information.</p>
    <p id="catalog-feedback" role="status" aria-live="polite"></p>
    <dialog id="selection-file-dialog" aria-labelledby="selection-file-title">
      <h3 id="selection-file-title">Preview a library selection</h3>
      <p class="source-note">Review a starter preset, selection file or ZIM transfer manifest against your catalog.</p>
      <label for="selection-preset">Starter preset</label>
      <select id="selection-preset">
        <option value="">Choose a preset</option>
        {% for key, name in (selection_presets|default({})).items() %}<option value="{{ key }}">{{ name }}</option>{% endfor %}
      </select>
      <label for="selection-file">Selection or transfer manifest JSON</label>
      <input id="selection-file" type="file" accept=".json,application/json">
      <p id="selection-file-feedback" role="status"></p>
      <ul id="selection-file-matches"></ul>
      <p id="selection-storage-summary" role="status"></p>
      <p id="selection-storage-capacity"></p>
      <button class="button" type="button" id="selection-file-apply" disabled>Select matching sources</button>
      <form method="dialog"><button class="button">Close</button></form>
    </dialog>
    {% set groups = (catalog|default({})).groups|default([]) %}
    <dialog id="source-dialog" aria-labelledby="source-dialog-title">
      <form id="source-form">
        <h3 id="source-dialog-title">Add source metadata</h3>
        <p class="source-note">Choose content to add to your offline library. Choose a PDF or EPUB to install it now, or save a URL-based profile for later acquisition. Publication is separate. <a href="#source-help" id="source-guide-link">Content source help</a></p>
        <input id="catalog-id" name="source_id" type="hidden">
        <p id="catalog-id-display" class="source-note" hidden></p>
        <div class="editor-grid">
          <div class="editor-wide" id="source-upload-row"><label for="source-upload-file">Upload PDF or EPUB (optional)</label><input id="source-upload-file" type="file" accept=".pdf,.epub,application/pdf,application/epub+zip"><small>Choose a PDF or EPUB to populate its name and format automatically.</small></div>
          <div class="editor-wide">
            <label for="source-icon-file">Source icon</label>
            <span class="source-symbol" id="source-icon-preview" aria-hidden="true"></span>
            <input type="file" id="source-icon-file" accept="image/png,image/jpeg,image/webp">
            <button class="button" type="button" id="source-icon-remove">Remove icon</button>
          </div>
          <div class="editor-wide"><label for="catalog-title">Source name</label><input id="catalog-title" name="title" required maxlength="512"></div>
          <div class="editor-wide"><label for="catalog-url">Download URL</label><input id="catalog-url" name="source_url" type="url" maxlength="512">
            <small>Direct HTTP(S) download URL, if available.</small></div>
          <div><label for="catalog-format">Content format</label><select id="catalog-format" name="format"><option value="unspecified">Auto / not yet specified</option><option value="zim">Kiwix / ZIM</option><option value="pmtiles">PMTiles map</option><option value="pdf">PDF</option><option value="epub">EPUB</option><option value="json">JSON data</option><option value="csv">CSV data</option><option value="kolibri">Kolibri education</option><option value="catalog">Managed catalog</option></select></div>
          <div class="editor-wide" id="gis-picker" hidden><details><summary>Find USGS regional trail maps</summary>
            <label for="gis-role">Dataset</label><select id="gis-role"><option value="trails">Trails</option></select>
            <label for="gis-bounds">Region (west, south, east, north in decimal degrees)</label><input id="gis-bounds" placeholder="-73.5,41.2,-69.9,42.9">
            <button type="button" class="button" id="gis-search">Find regional products</button><p class="source-note" id="gis-feedback" role="status"></p>
            <label for="gis-results">Regional product</label><select id="gis-results" disabled><option value="">Select a product</option></select>
            <button type="button" class="button" id="gis-choose" disabled>Use selected product</button>
          </details></div>
          <div class="editor-wide"><label for="catalog-description">Description (optional)</label><textarea id="catalog-description" name="description" maxlength="512"></textarea></div>
        </div>
        <fieldset class="editor-grid">
          <legend>Update discovery</legend>
          <div><label for="catalog-update-method">Discovery method</label>
            <select id="catalog-update-method" name="update_method">
              <option value="">Automatic by format</option>
              <option value="kiwix">Kiwix OPDS / Metalink (ZIM)</option>
              <option value="archive">Internet Archive editions (ZIM)</option>
              <option value="builds">Protomaps map builds (PMTiles)</option>
              <option value="gis">Regional GIS archive (USGS)</option>
              <option value="head">HTTPS HEAD / ETag (PDF, EPUB)</option>
              <option value="kolibri">Kolibri channel</option>
              <option value="manual">Manual / unsupported</option>
            </select>
          </div>
          <div class="editor-wide"><label for="catalog-update-endpoint">Update discovery endpoint (optional)</label>
            <input id="catalog-update-endpoint" name="update_endpoint" type="url" maxlength="512" aria-describedby="update-endpoint-hint">
            <small id="update-endpoint-hint">Leave blank to use the provider default.</small>
          </div>
          <div><label for="catalog-update-policy">Update policy</label>
            <select id="catalog-update-policy" name="update_policy">
              <option value="notify">Notify only</option>
              <option value="recommend">Recommend from document capability</option>
              <option value="automatic">Automatic</option><option value="scheduled">Scheduled</option>
              <option value="disabled">Disabled (no periodic checks)</option>
            </select>
          </div>
          <div><label for="catalog-update-window-start">Maintenance window start (server local)</label>
            <input id="catalog-update-window-start" name="update_window_start" type="time"></div>
          <div><label for="catalog-update-window-end">Maintenance window end (server local)</label>
            <input id="catalog-update-window-end" name="update_window_end" type="time"></div>
          <p class="source-note editor-wide">Unattended replacement requires installed, verified content and current publisher evidence. PDF and EPUB require a strong validator at the exact configured HTTPS URL; a changed file is not proof of a newer edition. Windows may cross midnight; work that has already started can run past the end.</p>
          <div class="editor-wide"><button class="button" type="button" id="test-update-endpoint">Test endpoint</button>
            <p class="source-note" id="update-endpoint-feedback" role="status"></p>
          </div>
        </fieldset>
        <details id="source-editor-groups" hidden>
          <summary>Organization <span id="editor-group-count" class="source-note"></span></summary>
          <p class="source-note">Choose memberships for this source. <a href="/admin/organization">Manage organization</a>.</p>
          {% for kind in ['categories','tags','collections'] %}
          <details class="membership-section" data-editor-group="{{ kind }}">
            <summary>{{ kind|capitalize }} <span data-membership-count></span></summary>
            <div class="membership-options">
            {% for group in groups|selectattr("kind","equalto",kind)|sort(attribute="name") %}
              <label class="membership-option"><input type="checkbox" value="{{ group.group_id }}" data-editor-member>{{ group.name }}</label>
            {% else %}
              <p class="source-note">No {{ kind }} available. <a href="/admin/organization">Manage organization</a>.</p>
            {% endfor %}
            </div>
            {% if kind == 'tags' %}
            <label for="editor-new-tag">Create and assign a new tag (optional)</label>
            <input id="editor-new-tag" maxlength="100" autocomplete="off">
            {% endif %}
          </details>
          {% endfor %}
        </details>
        <details id="source-advanced">
          <summary>Advanced Details</summary>
          <p class="source-note">Optional publisher-supplied metadata. These values alone do not establish verification or enable acquisition.</p>
          <div class="editor-grid">
            <div><label for="catalog-author">Author</label><input id="catalog-author" name="author" maxlength="512"></div>
            <div><label for="catalog-publisher">Publisher</label><input id="catalog-publisher" name="publisher" maxlength="512"></div>
            <div><label for="catalog-edition">Edition / release</label><input id="catalog-edition" name="edition" maxlength="512"></div>
            <div><label for="catalog-language">Language</label><input id="catalog-language" name="language" maxlength="512"></div>
            <div><label for="catalog-size">Expected size in bytes (candidate metadata)</label><input id="catalog-size" name="expected_size_bytes" inputmode="numeric" pattern="[1-9][0-9]{0,19}" maxlength="20"></div>
            <div><label for="catalog-search-enabled">Include in global search</label><select id="catalog-search-enabled" name="search_enabled"><option value="">Default (enabled)</option><option value="yes">Enabled</option><option value="no">Disabled</option></select></div>
            <div class="editor-wide"><label for="catalog-publisher-md5">Publisher MD5 (optional map checksum)</label><input id="catalog-publisher-md5" name="publisher_md5" pattern="[a-fA-F0-9]{32}" maxlength="32"></div>
            <div class="editor-wide"><label for="catalog-publisher-sha1">Publisher SHA-1 (optional ZIM checksum)</label><input id="catalog-publisher-sha1" name="publisher_sha1" pattern="[a-fA-F0-9]{40}" maxlength="40"></div>
            <div class="editor-wide" data-map-field hidden><label for="catalog-map-overlay">Map overlay role</label><select id="catalog-map-overlay" name="map_overlay"><option value="">Basemap</option><option value="trails">Trails</option></select></div>
            <input type="hidden" id="catalog-map-region" name="map_region">
            <div class="editor-wide" data-map-field hidden><label for="catalog-map-overlay-layer">Vector tile layer name</label><input id="catalog-map-overlay-layer" name="map_overlay_layer" maxlength="63" pattern="[A-Za-z][A-Za-z0-9_]{0,62}"></div>
            <div class="editor-wide" data-map-field hidden><label for="catalog-map-etag">Publisher ETag (optional GIS representation pin)</label><input id="catalog-map-etag" name="map_etag" maxlength="202"></div>
            <div class="editor-wide" data-map-field hidden><label for="catalog-map-input-layer">GIS feature class</label><input id="catalog-map-input-layer" name="map_input_layer" maxlength="63" pattern="[A-Za-z][A-Za-z0-9_]{0,62}"></div>
            <div class="editor-wide"><label for="catalog-provider">Registered catalog provider (managed catalogs only)</label><input id="catalog-provider" name="catalog_provider" maxlength="63" pattern="[a-z0-9][a-z0-9-]{0,62}"></div>
            <div class="editor-wide"><label for="catalog-kolibri-channel-id">Kolibri channel ID (education only)</label><input id="catalog-kolibri-channel-id" name="kolibri_channel_id" maxlength="32" pattern="[a-f0-9]{32}"></div>
            <div class="editor-wide" data-structured-field hidden><label for="catalog-data-record-path">JSON record path (optional)</label><input id="catalog-data-record-path" name="data_record_path" maxlength="512" placeholder="e.g. results.items"><p class="source-note">Leave empty for a top-level array. Use dot-separated object keys.</p></div>
            <div class="editor-wide" data-structured-field hidden><label for="catalog-data-columns">Displayed columns (optional)</label><input id="catalog-data-columns" name="data_columns" maxlength="512" placeholder="name,city,frequency"><p class="source-note">Comma-separated field names in display order; leave empty to discover columns. JSON nested scalar fields may use dot-separated paths.</p></div>
            <div class="editor-wide" data-structured-field hidden><label for="catalog-data-title-field">Record title field (optional)</label><input id="catalog-data-title-field" name="data_title_field" maxlength="512" placeholder="name"><p class="source-note">Use a displayed column for record headings.</p></div>
            <div class="editor-wide" data-structured-field hidden><label for="catalog-data-index">Streaming CSV import settings (optional)</label><input id="catalog-data-index" name="data_index" maxlength="512" placeholder='{"compression":"gzip","delimiter":"\\t"}'><p class="source-note">For large CSV archives; requires explicit columns and title. Leave empty for small datasets.</p></div>
            <div class="editor-wide" data-structured-field hidden><label for="catalog-data-range-labels">Numeric range labels (optional)</label><input id="catalog-data-range-labels" name="data_range_labels" maxlength="512" placeholder='["value","category",[[0,10,"Low"],[10,20,"Medium"]]]'></div>
            <div class="editor-wide"><label for="catalog-sha256">Expected SHA-256 (candidate metadata)</label><input id="catalog-sha256" name="sha256" pattern="[a-fA-F0-9]{64}" maxlength="64"></div>
            <div class="editor-wide"><label for="catalog-provenance">Provenance / source of metadata</label><textarea id="catalog-provenance" name="provenance" maxlength="512"></textarea></div>
            <div class="editor-wide"><label for="catalog-license">License / rights note</label><input id="catalog-license" name="license" maxlength="512"></div>
          </div>
        </details>
        <div id="source-form-busy" class="busy-indicator" role="status" aria-live="polite" hidden><span class="busy-spinner" aria-hidden="true"></span><span id="source-form-busy-text"></span></div>
        <p id="source-form-feedback" role="alert" tabindex="-1"></p>
        <div class="editor-actions"><button class="button" type="button" id="source-cancel">Cancel</button><button class="button editor-save" type="submit">Save source</button></div>
        <p class="source-note">For the full offline guide, use Content source guide on the Sources page.</p>
      </form>
    </dialog>
    <dialog id="source-guide" aria-labelledby="source-help-title">
      <section id="source-help" class="source-note" aria-labelledby="source-help-title">
  <h3 id="source-help-title">Adding offline content sources</h3>
  <p>This guide is stored with {{ product_name }} and remains available without internet access. Finding and downloading new content generally requires connectivity.</p>
  <h4>1. Find content</h4>
  <p>For Kiwix archives, browse the <a href="https://library.kiwix.org/">Kiwix library</a> or <a href="https://download.kiwix.org/zim/">official ZIM download directory</a>. Choose your language, edition and archive size. Copy the direct .zim download link rather than the catalog or article page. For PDF documents, use the original publisher, for example <a href="https://www.ready.gov/">Ready.gov</a>, and look for a direct HTTPS PDF link. Check permission to store and distribute the material offline.</p>
  <h4>2. Add a source profile</h4>
  <p>Choose Add Source and select a local PDF or EPUB to populate its title from its filename and install it in one operation. Alternatively, enter a recognizable name and optionally a direct artifact URL, confirm or select the format, optionally describe the collection, and Save source. A stable ID is generated automatically and retained when editing. A normal website URL is not a downloadable archive. Unsupported formats can be recorded but cannot be acquired or read.</p>
  <h4>3. Review advanced details</h4>
  <p>Author, publisher, edition and language describe the content. Expected size and SHA-256 are the exact byte count and fingerprint of the intended file. Provenance records where the information came from; license records the permission to use it. Use trustworthy publisher metadata where available. A checksum calculated from a downloaded file can identify those bytes later, but does not independently prove their origin. Saving metadata does not verify it.</p>
  <h4>4. Acquire and verify</h4>
  <p><strong>ZIM:</strong> Set a supported HTTPS ZIM download URL, then use Download on the source card. The archive is verified before it can be published.</p>
  <p><strong>PDF:</strong> Use Download from URL for a configured HTTPS PDF link (up to three independently validated HTTPS redirects; query strings and private addresses remain unsupported), or Upload PDF to choose a file from your computer. Both support up to 16 MiB, compute missing size and SHA-256, and record provenance. A URL is optional for uploads. When publishing a PDF without a documented license, confirm you have permission to make it available to library users. Local or explicitly configured NFS storage is supported; the expected mount target and export must match.</p>
  <h4>5. Publish and read offline</h4>
  <p>After matching content is verified and its reader is ready, use Publish on the source card. Open the published collection from {{ product_name }} homepage, even without internet connectivity. PDFs use the browser PDF viewer; PDF full-text search is not yet supported.</p>
  <h4>6. Edit or remove</h4>
  <p>Edit display details without changing the stable ID. Unpublish before changing the artifact identity. Removing a published profile automatically unpublishes it and does not delete installed files. Changing the URL, size or checksum does not transfer verification to a different artifact. Active or unresolved acquisitions may block editing.</p>
</section>
      <form method="dialog"><button class="button">Close guide</button></form>
    </dialog>
    <section class="source-filters" id="source-filters-panel" aria-label="Filter sources" hidden>
      <div class="editor-grid">
        <div><label for="source-filter-publication">Publication</label><select id="source-filter-publication"><option value="">All</option><option value="published">Published</option><option value="unpublished">Unpublished</option><option value="unknown">Unknown</option></select></div>
        <div><label for="source-filter-download">Download</label><select id="source-filter-download"><option value="">All</option><option value="downloaded">Downloaded</option><option value="not-downloaded">Not downloaded</option><option value="unknown">Unknown / unverified</option></select></div>
        <div><label for="source-filter-format">Format</label><select id="source-filter-format"><option value="">All formats</option>{% for source_format in (catalog|default({})).sources|default([])|map(attribute="configuration.format")|unique|sort %}<option value="{{ source_format }}">{{ source_format|upper }}</option>{% endfor %}</select></div>
        {% for kind,label in [("categories","Category"),("collections","Collection"),("tags","Tag")] %}
        <div><label for="source-filter-{{ kind }}">{{ label }}</label><select id="source-filter-{{ kind }}"><option value="">All</option>{% for group in groups|selectattr("kind","equalto",kind)|sort(attribute="name") %}<option value="{{ group.group_id }}">{{ group.name }}</option>{% endfor %}</select></div>
        {% endfor %}
      </div>
      <div class="source-actions"><button class="button" type="button" id="source-filter-reset">Clear filters</button></div>
    </section>
    <p id="filtered-action-feedback" role="status" hidden></p>
    <p id="source-order-feedback" role="status"></p>
    <section class="group-panel" id="source-selection-panel" aria-label="Source selection">
      <div class="source-selection-bar" id="source-selection-bar">
        <label id="select-all-label" hidden><input type="checkbox" id="group-select-all" aria-label="Select all visible sources"><span id="select-all-text">Select all</span></label>
        <span id="group-count" class="source-note" aria-live="polite" hidden>0 selected</span>
        <button class="button" type="button" id="source-select-mode" aria-pressed="false">Select</button>
        <button class="button" type="button" id="selection-file-open" hidden>Presets and saved selections</button>
        <span id="source-filter-count" class="source-note" role="status"></span>
      </div>
      <div id="bulk-selection" hidden>
      <div class="source-actions" id="bulk-actions">
        <button class="button" type="button" id="bulk-publish" disabled>Publish</button>
        <button class="button" type="button" id="bulk-unpublish" disabled>Unpublish</button>
        <button class="button" type="button" id="bulk-preview" aria-controls="bulk-preview-result" aria-expanded="false">Batch download</button>
        <details id="bulk-more-actions">
          <summary class="button">More actions ▾</summary>
          <div>
            <button class="button" type="button" id="selection-file-menu">Presets and saved selections</button>
            <button class="button" type="button" id="selection-export">Export selected sources</button>
            <button class="button" type="button" id="transfer-export">Export ZIM verification manifest</button>
            <button class="button danger-action" type="button" id="bulk-remove">Remove sources</button>
          </div>
        </details>
      </div>
      <p class="source-note" id="bulk-action-note" role="status"></p>
      <div id="bulk-preview-result" hidden>
        <div id="bulk-preview-row">
          <div>
            <p id="bulk-preview-summary" role="status"></p>
            <p id="bulk-preview-capacity" class="source-note" role="status"></p>
          </div>
          <button class="button primary-action" type="button" id="bulk-queue" hidden>Start downloads</button>
        </div>
        <details id="bulk-preview-details" hidden>
          <summary>Storage details</summary>
          <p class="source-note" id="bulk-preview-storage"></p>
          <ul id="bulk-preview-sources"></ul>
        </details>
      </div>
      <p id="bulk-queue-feedback" role="status"></p>
        <details class="group-panel" id="group-panel">
          <summary>Organize sources</summary>
          <p class="source-note">Select source cards to assign groupings. <a href="/admin/organization">Manage categories, tags and collections separately.</a></p>
          <div class="editor-grid" id="bulk-group-fields" hidden>
            <div><label for="group-kind">Grouping type</label><select id="group-kind"><option value="categories">Categories</option><option value="collections">Collections</option><option value="tags">Tags</option></select></div>
            <div><label for="group-existing">Choose groupings (Ctrl/Command to select multiple)</label><select id="group-existing" multiple size="6">{% for group in groups|sort(attribute="name") %}<option data-kind="{{ group.kind }}" value="{{ group.group_id }}">{{ group.name }}</option>{% endfor %}</select></div>
            <div class="editor-wide"><label for="group-name">New tag name</label><input id="group-name" maxlength="100" autocomplete="off"></div>
          </div>
          <div class="source-actions">
            <button class="button" type="button" id="group-defaults" hidden>Add predefined categories</button>
            <button class="button" type="button" id="group-create" hidden>Create group</button>
            <button class="button" type="button" id="group-rename" hidden>Rename</button>
            <button class="button" type="button" id="group-delete" hidden>Delete group</button>
          </div>
          <div class="source-actions" id="bulk-group-actions" hidden>
            <button class="button" type="button" id="group-assign">Add groupings</button>
            <button class="button" type="button" id="group-unassign">Remove groupings</button>
            <button class="button" type="button" id="group-replace">Replace groupings</button>
            <button class="button" type="button" id="group-create-assign">Create tag &amp; assign</button>
          </div>

          <p id="group-feedback" role="status" aria-live="polite"></p>
          {% if not groups %}<p class="source-note">No groupings available yet. <a href="/admin/organization">Add starter categories and tags</a>.</p>{% endif %}
        </details>
      </div>
    </section>
    <p id="source-filter-empty" class="empty" hidden>No sources match the selected filters.</p>
    <div id="source-cards">
    {% for source in (catalog|default({})).sources|default([]) if source.configuration.get('map_overlay') != 'trails' %}
      {% set pub = source.publication %}
      {% set publication_label = 'Publication status unavailable' if pub.error else 'Published · available in library' if pub.published else ((pub.publication_reason or 'Reader unavailable') if pub.ready_for_publication else 'Enabled · reader unavailable') if pub.enabled else 'Unpublished · ready to publish' if pub.serving else 'Verified · ready to publish' if pub.ready_for_publication else 'Unpublished · ' + pub.publication_reason if pub.publication_reason else 'Unpublished · reader not ready' %}
      <div class="source-row">
      <div class="source-order-controls" hidden>
        <span data-order-grip aria-hidden="true">⠿</span>
        <button type="button" data-order-move="-1" aria-label="Move {{ source.profile.title }} up">↑</button>
        <button type="button" data-order-move="1" aria-label="Move {{ source.profile.title }} down">↓</button>
      </div>
      <label class="group-select" hidden><input type="checkbox" data-group-select value="{{ source.source_id }}" aria-label="Select {{ source.profile.title }} for grouping"></label>
      <details class="source-card" id="source-{{ source.source_id }}" data-source-id="{{ source.source_id }}" data-update-policy="{{ (source.automatic_update|default({})).policy|default('') }}" data-filter-title="{{ source.profile.title }}" data-filter-format="{{ source.configuration.format }}" data-filter-publication="{{ source.publication_filter|default('unknown') }}" data-filter-download="{{ source.download_filter|default('unknown') }}"{% for name in editable_fields %} data-catalog-{{ name|replace('_', '-') }}="{{ source.profile.get(name, source.configuration.get(name, '')) }}"{% endfor %}>
        <summary class="source-header">
          <span class="source-symbol">{% from 'source-icon.html.j2' import source_icon %}{{ source_icon(source.profile.title, source.profile.get('icon_png', ''), source.source_id) }}</span>
          <div>
            <h3>{{ source.profile.title }}</h3>
            <p class="source-subtitle">{{ source.configuration.format|upper }}{% if source.profile.description %} · {{ source.profile.description }}{% endif %}</p>

            {% set native_job = (source.kolibri or {}).get('job', {}) %}
            {% set native_active = source.adapter == 'kolibri' and (source.kolibri or {}).get('active') and not (source.kolibri or {}).get('publication_phase') %}
            {% set native_transfer = native_active and native_job.get('active') and native_job.get('state') == 'downloading' %}
            {% set native_total = native_job.get('expected_bytes', 0) %}
            {% set native_done = native_job.get('downloaded_bytes', 0) %}
            {% set native_measured = native_transfer and native_total is number and native_total > 0 and native_done is number and 0 <= native_done <= native_total %}
            <p class="source-note" data-field="transfer-summary"{% if not native_active %} hidden{% endif %}>{% if native_active %}{% if native_measured %}{{ native_job.get('phase') or ('Downloading update' if source.installed_verified else 'Downloading') }} · {{ ('%.1f' % (100 * native_done / native_total)) }}% · {{ native_done|filesizeformat }} / {{ native_total|filesizeformat }}{% else %}{{ native_job.get('phase') or 'Preparing operation' }}{% endif %}{% endif %}</p>
            <progress data-field="replacement-summary-progress" max="100" aria-label="Replacement update progress"{% if not (native_active and source.installed_verified) %} hidden{% endif %}{% if native_measured %} value="{{ 100 * native_done / native_total }}"{% endif %}></progress>
            {% if pub %}<span class="compact-publication" data-field="publication-summary">{{ "Published" if pub.published else (pub.publication_reason or "Reader unavailable") if pub.enabled and pub.ready_for_publication else "Reader unavailable" if pub.enabled else "" }}</span>{% endif %}
          </div>
          {% set update_row = header_state.rows|selectattr('source_id', 'equalto', source.source_id)|first|default({}) %}
          <span class="badge enabled" data-field="update-status" role="status"{% if not update_row %} hidden{% endif %}>{{ update_row.label|default('') }}</span>
          <span class="badge{% if source.installed_verified %} enabled{% endif %}" data-field="status" role="status">{% if not source.adapter %}Not yet supported{% elif source.adapter == 'catalog' %}{% set counts = source.catalog_status|default({}, true) %}{% if counts.error %}Status unavailable{% elif counts.downloaded %}{{ counts.downloaded }} downloaded · {{ counts.published }} published{% elif counts.unavailable %}Not installed or invalid{% else %}Not downloaded{% endif %}{% elif source.installed_verified %}{{ source.artifact.bytes | filesizeformat if source.artifact and source.artifact.bytes is number and source.artifact.bytes > 0 else 'Installed · size unavailable' }}{% elif source.adapter in ('pdf','epub') %}{{ 'Not installed or invalid' if source.artifact else 'Not downloaded' }}{% elif source.acquisition and not catalog.acquisition_stale %}{{ {'downloading':'Downloading','verifying':'Verifying','publishing':'Installing','failed':'Failed','retrying':'Retrying','interrupted':'Interrupted','not_started':'Not downloaded','unavailable':'Service unavailable'}.get(source.acquisition.state,'Waiting for status') }}{% elif catalog.acquisition_stale %}Status unavailable{% elif not source.artifact and not source.mutation_blocked %}Not downloaded{% else %}Waiting for status…{% endif %}</span>
          <span class="badge" data-batch-status role="status" hidden></span>
          <progress class="summary-progress" data-field="summary-progress" max="100" value="0" aria-label="Active download progress" hidden></progress>
        </summary>
        <div class="source-expanded">
        <div class="source-live">
          <button class="button" type="button" data-batch-cancel hidden>Cancel queued download</button>
          <p class="source-note" data-batch-feedback role="status" hidden></p>
          <p data-field="metrics" hidden></p>
          <progress data-field="transfer" max="100" value="0" aria-label="Archive download progress" hidden></progress>
          <p data-field="verification-label" hidden>Checksum verification in progress — percentage unavailable.</p>
          <progress data-field="verification" aria-label="Checksum verification in progress" hidden></progress>
          <p class="source-note" data-field="rate" hidden></p>
          <p data-field="detail" class="source-note" hidden></p>
        </div>
        {% set document = source.adapter in ('pdf','epub') %}
        {% set url_managed = source.configuration.source_url|default('', true)|trim %}
        {% set discovery = source.discovery|default({}) %}
        <p class="source-note" data-field="discovery-status">
          {% if discovery %}
            {% set effective_policy = (source.automatic_update|default({})).policy|default('notify' if discovery.periodic else 'disabled') %}{{ 'Update policy: ' ~ ('Notify only' if effective_policy == 'notify' else effective_policy|capitalize) }}
          {% endif %}
        </p>
        <p class="source-note" data-field="discovery-evidence" role="status" aria-live="polite"></p>
        {% if source.zim_download or (document and url_managed) or source.adapter == "kolibri" %}
        <p class="source-note" data-zim-replacement-status role="status" aria-live="polite"></p>
        <progress data-field="replacement-progress" max="100" aria-label="Replacement update progress" hidden></progress>
        <p class="source-note" data-replacement-feedback role="status" aria-live="polite"></p>
        {% endif %}
        <div class="source-actions" aria-label="Source actions">
          {# Legacy pinned-action placeholders cannot execute and must not
             masquerade as Download/Re-download/Update controls. #}
          {% if source.zim_download or (document and url_managed) %}
          <button class="button" type="button" data-review-zim-update
                  {% if not source.update_check or (source.update_check.state != "update_available" and not source.update_check.candidate_token) or not source.update_check.candidate_bytes or (source.replacement and source.replacement.state != "activated") %} hidden{% endif %}
                  data-update-sha256="{{ (source.update_check.candidate_sha256 or source.update_check.candidate_sha1 or source.update_check.candidate_md5 or source.update_check.candidate_token) if source.update_check else '' }}"
                  data-update-bytes="{{ source.update_check.candidate_bytes if source.update_check else '' }}">
            Download update
          </button>
          {% endif %}
          {% if source.zim_download and discovery.get("method") != "manual" %}<button class="button" type="button" data-zim-update-check{% if not source.installed_verified %} hidden disabled{% endif %}>Check for updates</button>{% endif %}
          {% if document and url_managed and (discovery.get("method") == "head" or not discovery) %}
          <button class="button" type="button" data-document-update-check{% if not source.installed_verified %} hidden disabled{% endif %}>Check for updates</button>
          {% endif %}
          {% if source.zim_download %}<button class="button" type="button" data-zim-download{% if source.installed_verified %} hidden{% endif %}{% if source.mutation_blocked or source.installed_verified %} disabled{% endif %}>Download</button>{% endif %}
          {% if source.zim_download %}
          <button class="button" type="button" data-zim-replacement="download" hidden>Download replacement</button>
          <button class="button" type="button" data-zim-replacement="restart" hidden>Restart update from zero</button>
          <button class="button" type="button" data-zim-replacement="cancel" hidden>Cancel replacement · keep partial</button>
          <button class="button" type="button" data-zim-replacement="activate" hidden>Publish update</button>
          <button class="button" type="button" data-zim-replacement="rollback" hidden>Roll back replacement</button>
          <button class="button" type="button" data-zim-replacement="discard" hidden>Discard preparation</button>
          {% endif %}
          {% if source.zim_download %}
          <button class="button" type="button" data-zim-control="pause" hidden>Pause</button>
          <button class="button" type="button" data-zim-control="resume" hidden>Resume</button>
          <button class="button" type="button" data-zim-control="revalidate" hidden>Recheck saved file (offline)</button>
          <button class="button" type="button" data-zim-control="retry" hidden>Retry (max 3)</button>
          <button class="button danger-action" type="button" data-zim-control="restart" hidden>Restart from beginning</button>
          <button class="button" type="button" data-zim-control="cancel-keep" hidden>Cancel · keep partial</button>
          <button class="button danger-action" type="button" data-zim-control="cancel" hidden>Cancel · discard partial</button>
          {% endif %}
          {% if document %}
          {% if url_managed %}
          <button class="button" type="button" data-zim-replacement="activate" hidden>Publish update</button>
          <button class="button" type="button" data-zim-replacement="rollback" hidden>Roll back replacement</button>
          {% endif %}
          {% if source.pdf_download %}
          <button class="button" type="button" data-pdf-download{% if pub.enabled %} hidden{% endif %}{% if pub.enabled or source.mutation_blocked or pub.error %} disabled{% endif %}>{{ 'Re-download' if source.installed_verified else 'Download from URL' }}</button>
          {% elif not url_managed %}
          <button class="button" type="button" data-pdf-upload{% if pub.enabled %} hidden{% endif %}{% if pub.enabled or source.mutation_blocked or pub.error %} disabled{% endif %}>{{ 'Replace' if source.installed_verified else 'Upload' }} {{ source.adapter|upper }}</button>
          <input type="file" accept=".{{ source.adapter }},{{ 'application/epub+zip' if source.adapter == 'epub' else 'application/pdf' }}" data-pdf-file hidden aria-label="Choose {{ source.adapter|upper }} file">
          {% endif %}
          {% endif %}
          {% if source.adapter == "catalog" %}
          <section data-item-catalog class="item-catalog">
            <div class="item-catalog-toolbar">
              <button class="button" type="button" data-items-open aria-expanded="false">Browse catalog</button>
              <button class="button" type="button" data-items-refresh hidden>Refresh catalog</button>
            </div>
            <div data-items-panel hidden>
              <div class="item-catalog-controls">
                <div class="item-search">
                  <input type="search" aria-label="Search catalog" placeholder="Search maps, parks, states…" data-items-query maxlength="256">
                  <button class="button" type="button" data-items-search>Search</button>
                </div>
                <div class="item-filters">
                  <label>Format <select data-items-format><option value="">All formats</option><option value="pdf">PDF</option><option value="jpeg">JPEG</option><option value="zip">ZIP</option></select></label>
                  <label><input type="checkbox" data-items-selected> Selected only</label>
                </div>
                <p data-items-feedback class="item-caption" role="status" aria-live="polite"></p>
                <progress data-items-loading aria-label="Catalog operation in progress" hidden></progress>
                <p data-items-operation class="item-message" role="status" aria-live="polite" hidden></p>
              </div>
              <div class="item-selection">
                <div class="item-action-grid">
                  <button class="button item-primary" type="button" data-items-download disabled>Download selected</button>
                  <button class="button item-primary" type="button" data-items-publish disabled>Publish selected</button>
                  <details class="item-action-menu" data-items-selection-menu>
                    <summary class="button">Selection ▾</summary>
                    <div class="item-menu-options">
                      <button class="button" type="button" data-items-select-all>Select matching</button>
                      <button class="button" type="button" data-items-deselect-all>Deselect matching</button>
                      <button class="button" type="button" data-items-clear-selection>Deselect all</button>
                    </div>
                  </details>
                  <button class="button" type="button" data-items-update disabled>Update selected</button>
                </div>
                <div data-items-download-status class="item-download-status" hidden>
                  <p data-items-download-label role="status" aria-live="polite"></p>
                  <progress data-items-download-progress aria-label="Selected file download progress" max="1" value="0"></progress>
                </div>
              </div>
              <div data-items-results class="item-results"></div>
              <div class="item-pagination"><button class="button" type="button" data-items-prev>Previous</button><span data-items-page></span><button class="button" type="button" data-items-next>Next</button></div>
            </div>
          </section>
          {% endif %}
          {% if source.adapter == "kolibri" %}
          <section data-kolibri-controls>
            <button class="button" type="button" data-kolibri-action="select">Select content</button>
            <button class="button" type="button" data-kolibri-action="resume" hidden>Resume download</button>
            <button class="button" type="button" data-kolibri-action="topics" hidden>Edit subjects</button>
            <button class="button" type="button" data-kolibri-action="update" hidden>Check for updates</button>
            <button class="button" type="button" data-kolibri-action="publish" hidden>Publish</button>
            <button class="button" type="button" data-kolibri-action="unpublish" hidden>Unpublish</button>
            <button class="button" type="button" data-kolibri-action="publish-update" hidden>Publish update</button>
            <button class="button" type="button" data-kolibri-action="rollback" hidden>Rollback to installed</button>
            <button class="button" type="button" data-kolibri-action="delete-staged" hidden>Delete staged update files</button>
            <button class="button" type="button" data-kolibri-action="delete" hidden>Delete downloaded files</button>
            <button class="button" type="button" data-kolibri-action="recover" hidden>Recover native publication</button>
            <a class="button" data-kolibri-browse href="/kolibri/en/learn/" hidden>Browse</a>
            <p class="source-note" data-kolibri-feedback role="status"></p>
            <progress data-kolibri-loading aria-label="Loading educational selection" hidden></progress>
            <progress data-kolibri-publication-progress max="100" aria-label="Current publication phase progress" hidden></progress>
            <p class="source-note" data-kolibri-publication-metrics hidden></p>
            <section data-kolibri-selector hidden>
              <button class="button" data-kolibri-root type="button">Channel root</button>
              <button class="button" data-kolibri-full type="button">Select entire channel</button>
              <p data-kolibri-topic></p>
              <div data-kolibri-topics></div>
              <p data-kolibri-count></p>
              <button class="button" data-kolibri-plan type="button">Estimate selection</button>
              <p data-kolibri-estimate role="status"></p>
              <progress data-kolibri-estimate-loading aria-label="Calculating selection estimate" hidden></progress>
              <button class="button" data-kolibri-download type="button" hidden>Download selected content</button>
              <progress data-kolibri-download-loading aria-label="Preparing download" hidden></progress>
              <button class="button" data-kolibri-save type="button" hidden>Save selection for batch download</button>
            </section>
          </section>
          {% endif %}
          {% if pub and source.adapter != "kolibri" %}
          <button class="button" type="button" data-field="publication-toggle" data-enabled="{{ 'true' if pub.enabled else 'false' }}" data-acknowledge-rights="{{ 'true' if pub.requires_rights_acknowledgement else 'false' }}"{% if not pub.enabled and ((not pub.serving and not pub.requires_rights_acknowledgement and not pub.ready_for_publication) or source.mutation_blocked) %} disabled{% endif %}>{{ 'Unpublish' if pub.enabled else 'Publish' }}</button>
          <a class="button" data-field="publication-browse" href="{{ pub.entry_path }}"{% if not pub.published %} hidden{% endif %}>Browse</a>
          {% endif %}
          <button class="button" type="button" data-catalog-edit="{{ source.source_id }}"{% if source.mutation_blocked or pub.error %} disabled{% endif %}>Edit</button>
          <details class="source-more-actions">
            <summary class="button">More actions</summary>
            <div class="source-actions">
              {% if document or source.zim_download %}
              <button class="button danger-action" type="button" data-delete-downloads{% if not document and not source.installed_verified %} hidden{% endif %}{% if source.mutation_blocked or pub.error or source.replacement %} disabled{% endif %}>Delete downloaded files</button>
              {% if source.zim_download %}
              <button class="button" type="button" data-zim-replacement="prepare" hidden>Prepare replacement from profile</button>
              {% endif %}
              {% if source.zim_download or (document and url_managed) %}<button class="button danger-action" type="button" data-delete-staged-update hidden>Delete staged update files</button>{% endif %}
              {% endif %}
              <button class="button danger-action" type="button" data-catalog-remove="{{ source.source_id }}"{% if source.mutation_blocked or pub.error %} disabled{% endif %}>Remove source</button>
            </div>
            <p class="source-note" data-delete-feedback role="status"></p>
            <div class="busy-indicator" data-deletion-busy hidden><span class="busy-spinner" aria-hidden="true"></span><span role="status">Deleting…</span></div>
          </details>
        </div>
        {% if source.zim_download %}<p class="source-note" data-zim-feedback role="status" aria-live="polite"></p>{% endif %}
        {% if document %}
        <div class="busy-indicator" data-pdf-busy hidden><span class="busy-spinner" aria-hidden="true"></span><span role="status" data-pdf-busy-text></span></div>
        <p class="source-note" data-pdf-feedback role="status"></p>
        {% if url_managed and not source.pdf_download %}<p class="source-note">Configured download URL is unsupported. Edit the source URL.</p>{% endif %}
        {% elif source.adapter != 'kolibri' and source.acquisition_reason and source.acquisition_reason != 'acquisition disabled pending storage safety integration' %}<p class="source-note" data-field="acquisition-reason">{{ source.acquisition_reason }}</p>{% endif %}
        {% if pub %}<p class="source-note" data-publication-feedback role="status"></p>{% endif %}
        {% if pub %}<p class="source-note" data-field="publication-status" role="status"{% if pub.published %} hidden{% endif %}>{{ publication_label }}</p>{% endif %}
        <dl class="source-metadata">
          {% for name in ('author', 'publisher', 'edition', 'language') %}
          {% set installed_edition = source.installed_edition if name == 'edition' else none %}
          {% set value = installed_edition or source.profile.get(name, '') %}
          <div{% if not value %} hidden{% endif %}><dt>{{ 'Installed edition' if installed_edition else name|capitalize }}:</dt><dd data-source-profile="{{ name }}">{{ value }}</dd></div>
          {% endfor %}
        </dl>
        {% if source.configuration.format == 'pmtiles' and not source.configuration.get('map_overlay') %}
        <details class="map-overlay-manager" data-map-overlays>
          <summary>Map overlays</summary>
          <p class="source-note">Choose a layer and region to manage its offline map coverage. Downloads continue in the background.</p>
          <div class="map-overlay-filters">
            <label>Layer <select data-overlay-role><option value="trails">USGS trails</option></select></label>
            <label>State or territory <select data-overlay-region><option value="">Choose a region</option></select></label>
            <label data-overlay-search-field>Filter products <input data-overlay-search type="search" placeholder="Product or region name"></label>
            <button class="button" type="button" data-overlay-find>Find products</button>
          </div>
          <label class="source-note"><input type="checkbox" data-overlay-alternatives> Show alternate formats for the same coverage</label>
          <p class="source-note" data-overlay-help>Choose a state or territory to find official USGS trail packages. GeoPackage is preferred; alternate formats contain the same coverage.</p>
          <p class="source-note" data-overlay-feedback role="status" aria-live="polite"></p>
          <p class="source-note" data-overlay-selection-status role="status">0 selected</p>
          <div class="source-actions">
            <button class="button" type="button" data-overlay-select-all disabled>Select all shown</button>
            <button class="button" type="button" data-overlay-select-none disabled>Deselect all</button>
            <button class="button" type="button" data-overlay-bulk="download" disabled>Download selected</button>
            <button class="button" type="button" data-overlay-bulk="publish" disabled>Publish selected</button>
            <button class="button" type="button" data-overlay-bulk="update" disabled>Update selected</button>
            <button class="button danger-action" type="button" data-overlay-bulk="remove" disabled>Remove selected</button>
          </div>
          <div data-overlay-results></div>
        </details>
        {% endif %}
        <details class="source-organization" data-source-organization>
          {% set counts = namespace(categories=0, collections=0, tags=0) %}
          {% for group in groups if source.source_id in group.source_ids %}
            {% if group.kind == 'categories' %}{% set counts.categories = counts.categories + 1 %}
            {% elif group.kind == 'collections' %}{% set counts.collections = counts.collections + 1 %}
            {% elif group.kind == 'tags' %}{% set counts.tags = counts.tags + 1 %}{% endif %}
          {% endfor %}
          <summary>Organization <span class="organization-summary-count">{{ counts.categories }} categories · {{ counts.collections }} collections · {{ counts.tags }} tags</span></summary>
          <div class="source-organization-body">
          {% for kind,label,singular in [('categories','Categories','category'),('collections','Collections','collection'),('tags','Tags','tag')] %}
          <div class="source-membership-kind" data-source-membership="{{ kind }}">
            <span class="membership-kind-label">{{ label }}</span>
            <div class="source-membership-chips">
              {% set assigned = namespace(any=false) %}
              {% for group in groups if group.kind == kind and source.source_id in group.source_ids %}
              {% set assigned.any = true %}
              <button class="button membership-chip" type="button" data-membership-remove="{{ group.group_id }}" aria-label="Remove {{ group.name }} from {{ source.profile.title }}">{{ group.name }} ×</button>
              {% endfor %}
              {% if not assigned.any %}<span class="membership-empty">None assigned</span>{% endif %}
            </div>
            <button class="button membership-add" type="button" data-membership-toggle aria-expanded="false" aria-controls="membership-{{ source.source_id }}-{{ kind }}" aria-label="Add {{ singular }}">+ Add</button>
            <div class="membership-picker-content" id="membership-{{ source.source_id }}-{{ kind }}" hidden>
              <input type="search" data-membership-search placeholder="Search {{ label|lower }}" aria-label="Search {{ label|lower }}">
              <p class="source-note" data-membership-empty role="status" hidden></p>
              <ul data-membership-options aria-label="Available {{ label|lower }}"></ul>
              <div class="membership-create-row"><input data-membership-name maxlength="100" placeholder="New name" aria-label="New {{ label|lower }} name">
                <button class="button" type="button" data-membership-create>Create and add</button>
              </div>
            </div>
          </div>
          {% endfor %}
          <p class="membership-manage"><a href="/admin/organization">Manage organization</a></p>
          <p class="source-note" data-membership-feedback role="status"></p>
          </div>
        </details>
        <details class="source-technical">
          <summary>Technical details</summary>
          {% if discovery %}
          <p class="source-note">Update discovery: {{ {'head': 'HTTPS / ETag', 'kiwix': 'Kiwix OPDS / Metalink', 'archive': 'Internet Archive editions', 'builds': 'Protomaps map builds', 'manual': 'Manual update discovery'}.get(discovery.method, 'Unknown') }}</p>
          {% endif %}
          {% set auto = source.automatic_update %}
          <p class="source-note" data-field="automatic-update"{% if not auto %} hidden{% endif %}>{% if auto %}Update policy: {{ 'Recommendation pending (checks disabled)' if source.configuration.update_policy == 'recommend' else 'Notify only' if auto.policy == 'notify' else auto.policy|capitalize }}{% if auto.next %} · {{ auto.next }}{% endif %}{% if auto.check %} · {{ auto.check }}{% endif %}{% if auto.attempt %} · Last automatic attempt: {{ auto.attempt }}{% endif %}{% if auto.server_time %} · Server local: {{ auto.server_time }} ({{ auto.time_zone }}){% endif %}{% endif %}</p>

          <p class="source-note" data-field="update-evidence">
            {% if source.update_check %}{{ source.update_check.evidence }}{% endif %}
          </p>
        {% if document %}
          <p class="source-note" data-field="document-capability">{% if source.document_capability %}Update capability: {{ source.document_capability.evidence }}{% if source.document_capability.recommended_policy %} · Recommended: {{ 'Notify only' if source.document_capability.recommended_policy == 'notify' else 'Disabled' }}{% endif %}{% endif %}</p>
          {% if url_managed %}<button type="button" class="button" data-document-capability-check>Recheck update capability</button>{% endif %}
        {% endif %}
        {% if source.zim_download or (document and url_managed) %}
        <p class="source-note" data-field="update-details"{% if not source.update_check or source.update_check.state != "update_available" and not source.update_check.candidate_token %} hidden{% endif %}>
        {% if source.update_check and (source.update_check.state == "update_available" or source.update_check.candidate_token) %}
          {% if (source.automatic_update|default({})).policy == "disabled" %}Saved publisher result (updates disabled) · {% endif %}Installed edition: {{ source.update_check.installed_edition }} · Publisher edition: {{ source.update_check.candidate_edition }}
          {% if source.update_check.candidate_bytes %}
            · Estimated transfer and staging: {{ source.update_check.candidate_bytes | filesizeformat }}
            · Installed and candidate archives together:
              {{ ((source.artifact.bytes + source.update_check.candidate_bytes) | filesizeformat)
                 if source.installed_verified and source.artifact and source.artifact.bytes else 'unknown' }}
          {% endif %}
          · Check recorded: {{ source.update_check.checked_at }}
          · Candidate: {{ source.update_check.candidate_url }}
          · The installed edition remains in service until you publish the verified update.
        {% endif %}
        </p>
        {% endif %}

          <dl class="storage-status source-details">
            {% if document %}
            {% for key, label in [('source_url','Source URL'),('expected_size_bytes','Expected size (bytes)'),('sha256','Expected SHA-256')] %}
            {% set value = source.configuration.get(key, '') %}
            <dt{% if not value %} hidden{% endif %}>{{ label }}</dt><dd data-source-config="{{ key }}"{% if not value %} hidden{% endif %}>{{ value }}</dd>
            {% endfor %}
            {% for key, label in [('filename','Artifact filename'),('bytes','Artifact size (bytes)'),('sha256','Artifact SHA-256')] %}
            {% set value = (source.artifact|default({}, true)).get(key, '') %}
            <dt{% if value == '' %} hidden{% endif %}>{{ label if value != '' else '' }}</dt><dd data-source-artifact="{{ key }}"{% if value == '' %} hidden{% endif %}>{{ value }}</dd>
            {% endfor %}
            {% else %}
            {% for key, label in [('source_url','Source URL'),('expected_size_bytes','Expected size (bytes)'),('sha256','Expected SHA-256')] if source.configuration.get(key) %}
            <dt>{{ label }}</dt><dd>{{ source.configuration.get(key) }}</dd>
            {% endfor %}
            {% if source.artifact %}
            {% if source.artifact.filename %}<dt>Artifact filename</dt><dd>{{ source.artifact.filename }}</dd>{% endif %}
            <dt>Artifact size (bytes)</dt><dd>{{ source.artifact.bytes }}</dd>
            <dt>Artifact SHA-256</dt><dd>{{ source.artifact.sha256 }}</dd>
            {% endif %}
            {% endif %}
            {% if not document and source.adapter %}<dt>Last sample</dt><dd data-field="sample">—</dd>{% endif %}
            {% if source.zim_download or (source.acquisition|default({}, true)).get("attempt_history") %}
            <dt>Last successful acquisition</dt><dd data-field="last-acquisition">—</dd>
            <dt>Recent download attempts</dt><dd data-field="acquisition-history">No attempts recorded.</dd>
            {% endif %}
          </dl>
        </details>
          {% set rights = source.rights|default({}) %}
          {% set values = rights.get('values', {}) %}
          {% set rights_labels = [["content_license","Content license / redistribution note"],["content_policy_url","Content license / policy URL"],["content_attribution","Content attribution / restrictions"],["artwork_holder","Artwork rights holder"],["artwork_license","Artwork copyright license"],["artwork_license_url","Artwork copyright license URL"],["artwork_attribution","Artwork attribution"],["artwork_provenance","Artwork provenance"],["artwork_policy_url","Artwork policy / license URL"],["permission_status","Logo / trademark permission"],["artwork_restrictions","Artwork conditions / non-endorsement"]] %}
          {% set statuses = dict([["unknown","Unknown / not verified"],["not_requested","Not requested"],["pending","Requested / pending"],["granted","Granted / confirmed permitted"],["conditional","Conditional"],["denied","Denied"],["not_applicable","Not applicable (generic / project artwork)"]]) %}
        <details class="source-rights" data-source-rights>
          <summary>License / permissions</summary>
          <div class="source-rights-body">
            <p class="source-note">Content rights and artwork copyright are separate from logo/trademark permission. These records do not authorize publication or change the existing publication safeguards.</p>
            <dl class="storage-status source-details">
              <dt>Content publisher</dt><dd data-rights-context="publisher">{{ rights.get('publisher') or source.profile.get('publisher') or 'Unknown' }}</dd>
              <dt data-recorded-license-label{% if rights.get('recorded_license') == values.get('content_license') %} hidden{% endif %}>Recorded configuration license</dt><dd data-rights-context="recorded_license"{% if rights.get('recorded_license') == values.get('content_license') %} hidden{% endif %}>{{ rights.get('recorded_license') or source.configuration.get('license') or 'Unknown' }}</dd>
              <dt>Content provenance</dt><dd data-rights-context="content_provenance">{{ rights.get('content_provenance') or source.configuration.get('provenance') or 'Unknown' }}</dd>
              {% for key,label in rights_labels %}
              <dt>{{ label }}</dt><dd data-rights-value="{{ key }}">{% if key == 'permission_status' %}{{ statuses.get(values.get(key,'unknown'),'Unknown / not verified') }}{% elif key.endswith('_url') and values.get(key) %}<a href="{{ values[key] }}" rel="noreferrer">{{ values[key] }}</a>{% else %}{{ values.get(key) or 'Unknown / not recorded' }}{% endif %}</dd>
              {% endfor %}
            </dl>
            <p class="source-note" data-rights-changed{% if not rights.get('artwork_changed') %} hidden{% endif %}>Artwork changed. Earlier permission evidence is not applied to the current icon. Review before saving.</p>
            <div class="source-rights-actions"><button type="button" class="button" data-rights-edit>Edit license / permissions</button><button type="button" class="button" data-rights-export>Export metadata</button></div>
            <form class="source-rights-editor" data-rights-editor hidden>
              {% for key,label in rights_labels %}
              <label>{{ label }}{% if key == 'permission_status' %}<select name="{{ key }}">{% for value,status in statuses.items() %}<option value="{{ value }}">{{ status }}</option>{% endfor %}</select>{% else %}<input name="{{ key }}" maxlength="512"{% if key.endswith('_url') %} type="url"{% endif %}>{% endif %}</label>
              {% endfor %}
              <p class="source-note">Enter only documented evidence. Do not include private correspondence or personal contact details. Import applies only after Save.</p>
              <label>Import metadata (JSON)<input type="file" accept=".json,application/json" data-rights-import></label>
              <div class="source-rights-actions"><button type="submit" class="button">Save permissions</button><button type="button" class="button" data-rights-cancel>Cancel</button></div>
            </form>
            <p class="source-note" data-rights-feedback role="status"></p>
          </div>
        </details>
        </div>
      </details></div>
    {% else %}
      <p class="empty">No managed sources configured.</p>
    {% endfor %}
    </div>
    </div>
    {% endif %}
  </main>
  <script id="admin-session-script">
    window.axiomCsrfHeaders = () => {
      const token = document.querySelector('meta[name="theaxiom-csrf"]')?.content;
      return token ? {'X-Axiom-CSRF':token} : {};
    };
    document.getElementById('admin-logout')?.addEventListener('click', async () => {
      const response = await axiomFetch('/api/admin/logout', {
        method:'POST',headers:{...((typeof window !== 'undefined' && window.axiomCsrfHeaders?.()) || {}),'Content-Type':'application/json',...window.axiomCsrfHeaders()},
        body:'{}',cache:'no-store'
      });
      if (response.ok) window.location.assign('/admin/login');
    });
  </script>
  <script id="mobile-admin-script">
    (() => {
      const media = matchMedia('(max-width: 640px)');
      const menu = document.getElementById('mobile-admin-menu');
      const logout = document.getElementById('admin-logout');
      const toolbar = menu.closest('nav');
      const menus = [...toolbar.querySelectorAll(':scope > details')];
      document.getElementById('mobile-admin-tools').append(logout);
      function measure() {
        toolbar.style.setProperty('--admin-toolbar-height', toolbar.getBoundingClientRect().height + 'px');
      }
      new ResizeObserver(measure).observe(toolbar);
      function layout() {
        document.body.classList.toggle('compact-admin', media.matches);
        for (const item of menus) item.open = false;
        measure();
      }
      menu.querySelector('div').addEventListener('click', () => {
        menu.open = false;
        if (!document.querySelector('dialog[open]')) menu.querySelector('summary').focus({preventScroll:true});
      });
      for (const item of menus) item.addEventListener('toggle', () => {
        if (item.open) for (const other of menus) if (other !== item) other.open = false;
      });
      document.addEventListener('click', event => {
        for (const item of menus) if (!item.contains(event.target)) item.open = false;
      });
      document.addEventListener('keydown', event => {
        if (event.key !== 'Escape' || document.querySelector('dialog[open]')) return;
        const open = menus.find(item => item.open);
        if (open) {
          event.preventDefault();
          open.open = false;
          open.querySelector('summary').focus({preventScroll:true});
        }
      });
      media.addEventListener('change', layout);
      layout();
    })();
  </script>
  {% if page == "sources" %}
  <script id="source-catalog-script">
    (() => {
      const feedback = document.getElementById('catalog-feedback');
      let revision = {{ (catalog|default({})).revision|default(none)|tojson }};
      window.axiomSourceRevision = () => revision;
      window.axiomSetSourceRevision = value => {
        if (Number.isInteger(value) && (revision === null || value >= revision)) revision = value;
      };
      {{ transfer_helpers() }}
      // Native transfers have their own lightweight status lane. Rendering the
      // complete catalog may involve unrelated archive/storage probes.
      let rendered = {{ catalog|default({})|tojson }};
      const nativeInitial = new Map((rendered.sources || []).filter(source => source.adapter === 'kolibri').map(source => [source.source_id, source.kolibri]));
      // Catalog discovery and selection are independent of source-card polling.
      for (const root of document.querySelectorAll('[data-item-catalog]')) {
        const sid = root.closest('[data-source-id]').dataset.sourceId;
        const el = name => root.querySelector('[data-items-'+name+']');
        let page = 1, revision = 0, busy = false, poll = null, deferred = null;
        let downloadSummary = null;
        const operationMessage = message => {el('operation').textContent=message;el('operation').hidden=!message;};
        const bytesLabel = bytes => bytes < 1048576 ? (bytes/1024).toFixed(0)+' KiB' : (bytes/1048576).toFixed(1)+' MiB';
        const transferLabel = transfer => {
          if (!transfer || transfer.phase==='connecting') return 'Connecting to publisher…';
          if (transfer.phase==='retrying') return 'Retry '+transfer.retry+' of 3 · waiting '+transfer.delay+'s';
          if (transfer.phase==='verifying') return 'Verifying · '+bytesLabel(transfer.received);
          if (transfer.phase==='installing') return 'Installing · '+bytesLabel(transfer.received);
          return (transfer.phase==='checking'?'Checking content · ':'Downloading · ')+bytesLabel(transfer.received)+(transfer.total?' / '+bytesLabel(transfer.total)+' ('+Math.min(100,Math.floor(100*transfer.received/transfer.total))+'%)':' received · total size unknown');
        };
        const renderDownload = summary => {
          downloadSummary=summary;
          if (!summary) return;
          const pending=summary.queued+summary.running;
          const finished=summary.completed+summary.failed+summary.cancelled+summary.interrupted;
          const total=pending+finished;
          el('download-status').hidden=!total && !summary.downloaded;
          el('download-label').textContent = [pending ? (summary.checking ? 'Checking or downloading selected files' : 'Downloading selected files') : 'Download status',
            total ? finished+' of '+total+' jobs finished' : '', summary.downloaded+' downloaded',
            summary.running+(summary.checking?' running':' downloading'), summary.queued+' queued',
            ...(summary.failed ? [summary.failed+' failed'] : []),
            ...(summary.cancelled ? [summary.cancelled+' cancelled'] : []),
            ...(summary.interrupted ? [summary.interrupted+' interrupted'] : []),
            summary.published+' published', ...(summary.updatable?[summary.updatable+' updates available']:[])].filter(Boolean).join(' · ');
          if(summary.active_transfer) el('download-label').textContent += ' — '+summary.active_transfer.title+': '+transferLabel(summary.active_transfer);
          const bar=el('download-progress');bar.hidden=!total;bar.max=Math.max(1,total);bar.value=finished;
          el('publish').disabled=!summary.publishable;
          el('download').disabled=!summary.downloadable;
          el('update').disabled=!summary.checkable;
        };
        let filters = {query:'', format:'', selected_only:false};
        const send = async data => {
          const response = await axiomFetch('/api/item-catalog', {method:'POST',
            headers:{...window.axiomCsrfHeaders(),'Content-Type':'application/json'},
            body:JSON.stringify({source_id:sid,...data})});
          const result = await axiomResponseJson(response);
          if (!response.ok) throw new Error(result.error || 'Catalog unavailable');
          return result;
        };
        const browse = () => send({action:'browse',...filters,page,count:25});
        const render = result => {
          revision = result.revision;
          renderDownload(result.download_summary);
          el('feedback').textContent = (result.catalog_count ? result.match_count+' matching / '+result.catalog_count+' catalog items · ' : 'No cached catalog · ')+
            result.selected_count+' selected'+(result.checked_at ? ' · Refreshed '+new Date(result.checked_at*1000).toLocaleString() : '')+
            (result.stale ? ' · Cache stale' : '')+(result.refresh==='running' ? ' · Refreshing…' :
            result.refresh==='failed' ? ' · Refresh failed; previous cache retained' : '');
          const list = el('results');
          const existing = new Map([...list.querySelectorAll(':scope > [data-item-id]')].map(row=>[row.dataset.itemId,row]));
          for(const child of [...list.children]) if(!child.dataset.itemId) child.remove();
          const wanted = new Set(result.items.map(item=>item.id));
          for(const [id,row] of existing) if(!wanted.has(id)) row.remove();
          let index=0;
          if(!result.items.length) {const empty=document.createElement('p');empty.className='item-caption';empty.textContent=result.catalog_count?'No matching items.':'Refresh catalog to load available items.';list.append(empty);}
          for (const item of result.items) {
            const active = item.job && ['queued','running'].includes(item.job.state);
            const transfer = item.job?.transfer;
            const statusText = active?(item.job.state==='running'?(item.job.operation==='catalog-check'?'Checking content…':transferLabel(transfer)):'Queued'):
              item.update_available?'Update available'+(item.published?' · Published':' · Downloaded'):
              item.published?'Published':item.installed?'Downloaded':item.job && ['failed','cancelled','interrupted'].includes(item.job.state)?'Download '+item.job.state+(item.job.detail?' · '+item.job.detail:''):
              (item.supported===false || (item.supported===undefined && item.format!=='pdf'))?'Not yet supported for download':'Not downloaded';
            const finalStatus = statusText+(item.installed && item.job && ['failed','cancelled','interrupted'].includes(item.job.state)
              ? ' · Last transfer '+item.job.state+(item.job.detail?' · '+item.job.detail:'') : '')+
              (!active && item.installed_bytes?' · '+bytesLabel(item.installed_bytes):'');
            const signature=JSON.stringify({...item,job:item.job?{...item.job,transfer:undefined}:null});
            const updateProgress=row=>{
              row.querySelector('.item-row-status').textContent=finalStatus;
              const bar=row.querySelector('.item-row-progress');
              bar.hidden=!(active && item.job.state==='running');
              if(transfer?.total && ['downloading','checking'].includes(transfer.phase)) {bar.max=transfer.total;bar.value=transfer.received;}
              else bar.removeAttribute('value');
            };
            const previous=existing.get(item.id);
            if(previous?.dataset.signature===signature) {
              updateProgress(previous);
              if(list.children[index]!==previous) list.insertBefore(previous,list.children[index]||null);
              index++; continue;
            }
            const row = document.createElement('div'); row.className = 'item-row';
            row.dataset.itemId=item.id;row.dataset.signature=signature;
            const label = document.createElement('label');
            const check = document.createElement('input'); check.type='checkbox'; check.checked=item.selected;
            check.disabled = Boolean(item.upstream_missing && !item.selected && !item.installed);
            check.id='catalog-check-'+sid+'-'+item.id;
            label.htmlFor=check.id;label.className='item-title';label.textContent=item.title;row.append(check,label);
            const details = document.createElement('div'); details.className='item-row-detail';
            details.textContent = [item.format.toUpperCase() || 'Unknown format',item.edition || 'Date unknown',
              ...item.places,item.rights_confirmed?'Public domain (publisher metadata)':'Rights need review',
              ...(item.upstream_missing?['No longer listed upstream']:[]),
              ...(item.metadata_changed?['Upstream metadata changed']:[]),
              ...(item.content_changed?['PDF content changed']:[]),
              ...(item.content_checked_at?['Content checked '+new Date(item.content_checked_at*1000).toLocaleString()]:[])].join(' · ');
            row.append(details);
            const status = document.createElement('div');status.className='item-row-status';
            const bar=document.createElement('progress');bar.className='item-row-progress';bar.setAttribute('aria-label','Current item transfer progress');
            row.append(status,bar);updateProgress(row);
            const actions=document.createElement('div');actions.className='item-row-actions';row.append(actions);
            const button = (title, fn) => {
              const b=document.createElement('button'); b.type='button'; b.className='button';
              b.textContent=title;if(title==='Delete downloaded files')b.classList.add('danger-action'); b.addEventListener('click',fn); actions.append(b);
            };
            if (item.metadata_reviewable && !active) button('Accept updated metadata',()=>{
              if(window.confirm('Accept the current upstream metadata for this selection? No file will be downloaded or published.'))
                perform({action:'accept-metadata',revision,item_id:item.id});
            });
            if (item.update_available && !active) button('Update',()=>{
              if(window.confirm('Download and verify the updated map? The old version is removed after successful replacement; publication is preserved.'))
                perform({action:'update',revision,ids:[item.id]});
            });
            if (item.downloadable && !active) button(item.job && ['failed','cancelled','interrupted'].includes(item.job.state)?'Retry download':'Download',()=>perform({action:'download',revision,ids:[item.id]}));
            if (item.published) {
              const link=document.createElement('a'); link.href=item.read_path; link.textContent='Open map'; actions.append(link);
              button('Unpublish',()=>perform({action:'publish',revision,item_id:item.id,enabled:false}));
            } else if(item.can_publish && !active) {
              button('Publish',()=>perform({action:'publish',revision,item_id:item.id,enabled:true}));
            }
            if(item.retained && !active) button('Delete downloaded files',async()=>{
              try {
                const preview=await send({action:'delete',revision,item_id:item.id});
                if(window.confirm('Delete '+preview.files.length+' local file(s) and unpublish this map?'))
                  await perform({action:'delete',revision,item_id:item.id,confirmation:preview.confirmation});
              } catch(e){el('feedback').textContent=e.message;}
            });
            if(active) button(item.job.operation==='catalog-check'?'Cancel check':'Cancel download',async()=>{
              try {
                const res=await axiomFetch('/api/acquisition-batch',{method:'POST',headers:{...window.axiomCsrfHeaders(),'Content-Type':'application/json'},body:JSON.stringify({cancel:item.job.id})});
                if(!res.ok) throw new Error('Cancellation failed');
                perform();
              } catch(e){el('feedback').textContent=e.message;}
            });
            if(previous) previous.replaceWith(row);
            if(list.children[index]!==row) list.insertBefore(row,list.children[index]||null);
            index++;
            check.addEventListener('change', () => perform({action:'select',revision,ids:[item.id],enabled:check.checked,
              filters:{...filters,page,count:25}}));
          }
          el('page').textContent = 'Page '+page+' of '+Math.max(1,Math.ceil(result.match_count/25));
          el('prev').disabled = page<=1; el('next').disabled = page*25>=result.match_count;
          for(const control of [el('prev'),el('next')]) delete control.dataset.itemsPreviouslyDisabled;
          clearTimeout(poll);
          if ((result.refresh==='running' || (downloadSummary && (downloadSummary.queued || downloadSummary.running)) || result.items.some(i=>i.job && ['queued','running'].includes(i.job.state))) && !el('panel').hidden) poll=setTimeout(()=>perform(),1200);
        };
        async function perform(action, message) {
          const interactive=Boolean(action || message);
          const quietSelection=action?.action==='select';
          if (busy) {if(interactive) {deferred=[action,message]; if(message)operationMessage(message);} return;}
          clearTimeout(poll);
          busy=true;
          if(interactive && !quietSelection) {
            operationMessage(message || ({download:'Queuing selected downloads…',update:'Queuing map updates…','update-selected':'Queuing map updates…','check-content':'Queuing content checks…','publish-selected':'Verifying and publishing selected files…',publish:'Updating publication…',refresh:'Starting catalog refresh…',select:'Saving selection…','accept-metadata':'Saving updated metadata…','select-matching':'Saving selection…','clear-selection':'Clearing selection…',delete:'Deleting files…'})[action?.action] || 'Working…');
            el('loading').hidden=false;
          }
          if(interactive) el('results').setAttribute('aria-busy','true');
          for (const control of interactive?root.querySelectorAll('button:not([data-items-open]),input,select'):[]) {
            control.dataset.itemsPreviouslyDisabled=String(control.disabled);
            control.disabled=true;
          }
          let errorText = '', outcome = '', selectionResult = null;
          try {
            if (action) {
              const response=await send(action);
              if(quietSelection) selectionResult=response;
              if(action.action==='download') outcome=response.queued+' download(s) queued';
              if(['update','update-selected'].includes(action.action)) outcome=response.queued+' update(s) queued';
              if(action.action==='check-content') outcome=response.queued+' content check(s) queued';
              if(action.action==='publish-selected') outcome=response.published+' published · '+response.already_published+' already published · '+response.skipped+' not ready'+(response.failed?' · '+response.failed+' failed':'');
            }
          } catch(error) {errorText=error.message;}
          try {
            let result = selectionResult || await browse();
            if (page>1 && (page-1)*25>=result.match_count) {
              page=Math.max(1,Math.ceil(result.match_count/25)); result=await browse();
            }
            render(result);
          } catch(error) {
            errorText=errorText || error.message;
            if(downloadSummary && (downloadSummary.queued || downloadSummary.running) && !el('panel').hidden)
              poll=setTimeout(()=>perform(),2500);
          }
          finally {
            busy=false;
            for (const control of root.querySelectorAll('[data-items-previously-disabled]')) {
              control.disabled=control.dataset.itemsPreviouslyDisabled==='true';
              delete control.dataset.itemsPreviouslyDisabled;
            }
            if(downloadSummary) {el('publish').disabled=!downloadSummary.publishable;el('download').disabled=!downloadSummary.downloadable;
              el('update').disabled=!downloadSummary.checkable;}
            el('results').removeAttribute('aria-busy');el('loading').hidden=true;
            if(errorText || outcome || interactive) operationMessage(errorText || outcome);
            if(deferred) {const next=deferred;deferred=null;perform(...next);}
          }
        }
        el('open').addEventListener('click',()=>{el('panel').hidden=!el('panel').hidden;
          el('open').setAttribute('aria-expanded',String(!el('panel').hidden));
          el('open').textContent=el('panel').hidden?'Browse catalog':'Hide catalog';el('refresh').hidden=el('panel').hidden;
          if (!el('panel').hidden) perform(undefined,'Loading catalog…'); else clearTimeout(poll);});
        el('refresh').addEventListener('click',()=>perform({action:'refresh'}));
        el('download').addEventListener('click',()=>{if(window.confirm('Download eligible selected files? Up to 128 MiB per PDF or 256 MiB per JPEG/ZIP will be reserved.')) perform({action:'download',revision});});
        el('update').addEventListener('click',()=>{if(downloadSummary?.checkable && window.confirm('Check and update '+downloadSummary.checkable+' installed selected file(s)? Unchanged files are kept; verified replacements preserve publication.')) perform({action:'update-selected',revision});});
        el('publish').addEventListener('click',()=>{if(downloadSummary?.publishable && window.confirm('Publish '+downloadSummary.publishable+' verified selected file(s) to the library?')) perform({action:'publish-selected',revision});});
        const filter = ()=>{filters={query:el('query').value,format:el('format').value,selected_only:el('selected').checked};page=1;perform(undefined,'Searching catalog…');};
        el('search').addEventListener('click',filter);
        el('query').addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();filter();}});
        el('selected').addEventListener('change',filter);
        el('format').addEventListener('change',filter);
        el('prev').addEventListener('click',()=>{if(page>1){page--;perform(undefined,'Loading results…');}});
        el('next').addEventListener('click',()=>{page++;perform(undefined,'Loading results…');});
        for (const [name,enabled] of [['select-all',true],['deselect-all',false]])
          el(name).addEventListener('click',()=>{el('selection-menu').open=false;perform({action:'select-matching',revision,enabled,filters});});
        el('clear-selection').addEventListener('click',()=>{
          el('selection-menu').open=false;
          perform({action:'clear-selection',revision});
        });

      }
      // Native educational selection is intentionally explicit and scoped.
      for (const panel of document.querySelectorAll('[data-kolibri-controls]')) {
        const card = panel.closest('[data-source-id]');
        const sid = card.dataset.sourceId;
        const feedback = panel.querySelector('[data-kolibri-feedback]');
        const publicationBar = panel.querySelector('[data-kolibri-publication-progress]');
        const publicationMetrics = panel.querySelector('[data-kolibri-publication-metrics]');
        let publicationSample = null, publicationReceived = 0;
        const duration = seconds => {
          const n = Math.max(0, Math.floor(seconds));
          return Math.floor(n/60)+'m '+String(n%60).padStart(2,'0')+'s';
        };
        const renderPublication = () => {
          const p = publicationSample;
          publicationBar.hidden = publicationMetrics.hidden = !p || p.state !== 'active';
          card.dataset.nativePhase = String(!publicationBar.hidden);
          if (publicationBar.hidden) return;
          const age = Math.max(0,(performance.now()-publicationReceived)/1000);
          const stale = age > 10;
          const measured = Number.isFinite(p.bytes_read) && Number.isFinite(p.total_bytes) &&
            p.total_bytes > 0 && p.bytes_read >= 0 && p.bytes_read <= p.total_bytes;
          const scanning = Number.isFinite(p.files_checked) && Number.isFinite(p.total_files) &&
            p.total_files > 0 && p.files_checked >= 0 && p.files_checked <= p.total_files;
          const details = ['Elapsed '+duration(p.elapsed_seconds+age), 'Phase '+duration(p.phase_elapsed_seconds+age)];
          if (measured) {
            publicationBar.value = 100*p.bytes_read/p.total_bytes;
            details.unshift(publicationBar.value.toFixed(1)+'% · '+size(p.bytes_read)+' / '+size(p.total_bytes)+' hashed');
            if (!stale && p.speed_bytes_per_second > 0 && p.last_progress_age_seconds != null && p.last_progress_age_seconds+age < 30) {
              details.push(size(p.speed_bytes_per_second)+'/s');
              if (Number.isFinite(p.eta_seconds)) details.push(duration(p.eta_seconds)+' remaining (phase only)');
            }
            if (p.last_progress_age_seconds != null) {
              const idle = p.last_progress_age_seconds+age;
              details.push('Last byte progress '+duration(idle)+' ago');
              if (idle >= 30) details.push('No recent byte progress; may be stalled');
            } else if (p.phase_elapsed_seconds+age >= 30) details.push('No byte progress reported; may be stalled');
          } else if (Number.isFinite(p.native_done) && Number.isFinite(p.native_total) && p.native_total > 0 &&
              !(p.phase === 'Annotating imported lessons' && p.native_done === p.native_total)) {
            publicationBar.value = 100*p.native_done/p.native_total;
            const nativeTransfer = p.phase === 'Downloading selected native resources';
            details.unshift(publicationBar.value.toFixed(1)+'% · '+(nativeTransfer ?
              size(p.native_done)+' / '+size(p.native_total)+' native resource transfer' :
              p.phase === 'Copying selected resources' ? 'Native resource copying' : 'Native import work (includes annotation)'));
            if (nativeTransfer && !stale && p.native_speed_bytes_per_second > 0 && p.native_done < p.native_total) details.push(size(p.native_speed_bytes_per_second)+'/s');
            if (nativeTransfer) details.push('Publisher checksums verified per resource');
            if (!stale && Number.isFinite(p.native_eta_seconds)) details.push(duration(p.native_eta_seconds)+' remaining (transfer phase only)');
            const idle = (p.last_progress_age_seconds ?? p.phase_elapsed_seconds)+age;
            if (p.last_progress_age_seconds != null) details.push('Last measured progress '+duration(idle)+' ago');
            if (idle >= 30) details.push('No recent measured progress');
          } else if (scanning) {
            publicationBar.value = 100*p.files_checked/p.total_files;
            details.unshift(publicationBar.value.toFixed(1)+'% · '+p.files_checked.toLocaleString()+' / '+p.total_files.toLocaleString()+' files checked');
            const idle = (p.last_progress_age_seconds ?? p.phase_elapsed_seconds)+age;
            if (p.last_progress_age_seconds != null) details.push('Last file progress '+duration(idle)+' ago');
            if (idle >= 30) details.push('No recent file progress; may be stalled');
          } else {
            publicationBar.removeAttribute('value');
            details.push(p.phase === 'Annotating imported lessons' && p.native_done === p.native_total ?
              'Native reported work complete · waiting for importer to finish' : p.native_process_running === true ? 'Native process running · progress unavailable' :
              p.native_process_running === false ? 'Native process exited · checking result' : 'Progress not measurable in this phase');
            if (p.phase_elapsed_seconds+age >= 30) details.push('No measured progress; activity cannot be confirmed from this phase alone');
          }
          if (stale) {
            publicationBar.hidden = true;
            details.push('Status stale · cannot confirm current activity');
          }
          publicationMetrics.textContent = details.join(' · ');
          header.textContent = p.phase+' · '+publicationMetrics.textContent;
          header.hidden = false;
          const compact = status?.installed ? updateBar : initialBar;
          const other = status?.installed ? initialBar : updateBar;
          other.hidden = true;
          compact.hidden = publicationBar.hidden;
          if (publicationBar.hasAttribute('value')) compact.value = publicationBar.value;
          else compact.removeAttribute('value');
        };
        setInterval(renderPublication, 1000);
        const selector = panel.querySelector('[data-kolibri-selector]');
        const topics = panel.querySelector('[data-kolibri-topics]');
        const count = panel.querySelector('[data-kolibri-count]');
        const estimate = panel.querySelector('[data-kolibri-estimate]');
        const estimateLoading = panel.querySelector('[data-kolibri-estimate-loading]');
        const selectionLoading = panel.querySelector('[data-kolibri-loading]');
        const download = panel.querySelector('[data-kolibri-download]');
        const downloadLoading = panel.querySelector('[data-kolibri-download-loading]');
        let submittingDownload = false;
        const save = panel.querySelector('[data-kolibri-save]');
        const chosen = new Set();
        let root = null, reviewed = null, editingTopics = false, updating = false, working = false, status = null, allowFull = false;
        const selectionActionLabel = () => updating ? 'Apply selection' : 'Download selected content';
        const post = async (action, extra={}) => {
          const response = await axiomFetch('/api/kolibri', {method:'POST',
            headers:{...window.axiomCsrfHeaders(), 'Content-Type':'application/json'},
            body:JSON.stringify({source_id:sid,revision:window.axiomSourceRevision(),action,...extra})});
          const data = await axiomResponseJson(response);
          if (!response.ok) throw new Error(data.error || 'Kolibri operation failed');
          return data;
        };
        const get = async (parent, signal) => {
          const response = await axiomFetch('/api/kolibri?'+new URLSearchParams({source_id:sid,...(parent?{parent}:{})}), {cache:'no-store', signal});
          const data = await axiomResponseJson(response);
          if (!response.ok) throw new Error(data.error || 'Kolibri unavailable');
          return data;
        };
        const header = card.querySelector('[data-field="transfer-summary"]');
        const initialBar = card.querySelector('[data-field="summary-progress"]');
        const updateBar = card.querySelector('[data-field="replacement-summary-progress"]');
        const renderTransfer = (stale = false) => {
          const job = status?.job || {};
          const active = status?.active && !status.publication_phase;
          const transfer = active && job.active ? transferStatus(job, !!status.installed) : null;
          const preparing = active && !transfer;
          let label = transfer?.text || (preparing ? job.phase || 'Preparing operation' : '');
          if (transfer && job.phase && job.phase !== 'Downloading resources') {
            label = job.phase + (job.state === 'downloading' && transfer.transferPercent > 0 ? ' · '+transfer.progress : '');
          }
          if (active && Number.isFinite(job.reused_bytes) && Number.isFinite(job.network_bytes)) {
            label += ' · Reused '+size(job.reused_bytes)+' · Network download '+size(job.network_bytes);
          }
          if (stale && (active || header.textContent)) label = (label || header.textContent) + ' · Status delayed; last available sample';
          header.textContent = label;
          header.hidden = !label;
          const visible = !!(transfer || preparing);
          for (const [bar, replacement] of [[initialBar,false],[updateBar,true]]) {
            bar.hidden = !visible || !!status?.installed !== replacement;
            if (transfer?.percent != null && (!job.phase || job.phase === 'Downloading resources')) bar.value = transfer.percent;
            else bar.removeAttribute('value');
          }
          if (status?.installed) {
            const badge = card.querySelector('[data-field="status"]');
            badge.textContent = size(status.installed.media_bytes);
            badge.className = 'badge enabled';
          } else if (active) {
            const badge = card.querySelector('[data-field="status"]');
            badge.textContent = job.state === 'verifying' ? 'Verifying' : job.state === 'downloading' ? 'Downloading' : 'Preparing';
            badge.className = 'badge';
          }
        };
        const refreshStatus = async (snapshot = null) => {
          if (submittingDownload || (working && !snapshot?.publication_phase && !snapshot?.active)) return;
          try {
            const next = snapshot || await get();
            if (submittingDownload) return;
            if (!next?.configured && status?.active) {
              renderTransfer(true);
              return;
            }
            status = next;
            if (status.configured) card.dataset.nativeStatusOwned = 'true';
            renderTransfer();
            publicationSample = status.publication_progress || null;
            publicationReceived = performance.now();
            renderPublication();
            const job = status.job || {};
            const active = status.active;
            card.dataset.nativeBusy = String(!!active || !!status.recovery_pending);
            for (const button of card.querySelectorAll('[data-catalog-edit], [data-catalog-remove]'))
              button.disabled = card.dataset.nativeBusy === 'true' || !status.configured || card.dataset.deletePosting === 'true';
            const pubSummary = card.querySelector('[data-field="publication-summary"]');
            if (pubSummary) pubSummary.textContent = status.published ? 'Published' : '';
            const pubStatus = card.querySelector('[data-field="publication-status"]');
            if (pubStatus) {
              pubStatus.hidden = !!status.published;
              pubStatus.textContent = status.publication_phase ? 'Publishing' :
                status.installed ? 'Verified · ready to publish' : 'Unpublished';
            }
            for (const button of panel.querySelectorAll('[data-kolibri-action]')) {
              const action = button.dataset.kolibriAction;
              button.hidden = !({
                topics: !!status.installed && !status.partial && !status.candidate, select: !status.installed && !status.partial, resume: status.partial && !active, update: !!status.installed && !status.candidate && !status.previous && !status.partial,
                publish: !!status.installed && !status.published, unpublish: status.published,
                'publish-update': status.candidate, rollback: status.previous && !status.candidate && !status.partial,
                'delete-staged': status.candidate || status.previous || status.partial_update, delete: (!!status.installed || status.partial) && !status.published, recover:status.recovery_pending
              })[action];
              button.disabled = active || !status.configured || (status.recovery_pending && action!=='recover');
            }
            panel.querySelector('[data-kolibri-browse]').hidden = !status.published;
            if (status.publication_phase) feedback.textContent = (status.direct_lifecycle && job.state === "downloading" ? "Updating native selection · " : "Publishing · ") + status.publication_phase;
            else if (publicationSample?.state === 'failed') feedback.textContent = 'Publication failed · '+(publicationSample.detail || 'Unknown error')+(status.recovery_pending ? ' · Recovery required; native readers closed.' : '');
            else if (publicationSample?.state === 'completed' && !status.recovery_pending) feedback.textContent = status.published ? 'Publication completed · Published' : 'Publication operation completed';
            else if (status.recovery_pending) feedback.textContent='Previous publication did not complete. Both native reader origins are closed.';
            else if (active) feedback.textContent = '';
            else if (status.partial) feedback.textContent = job.detail || 'Download interrupted. Resume to retain verified resources.';
            else if (job.state === 'failed') feedback.textContent = job.detail || 'Download failed';
            else if (status.installed) feedback.textContent = 'Installed version '+status.installed.version+' · '+size(status.installed.media_bytes)+
              (Number.isFinite(job.reused_bytes) && Number.isFinite(job.network_bytes) ? ' · '+(status.direct_lifecycle ? 'Estimated reused ' : 'Last acquisition reused ')+size(job.reused_bytes)+' · Network download '+size(job.network_bytes) : '');
            else if (status.retained_legacy_packages) feedback.textContent = 'Legacy migration packages retained for separate cleanup review.';
            else if (!selector.hidden) { /* preserve the active selection status */ }
            else feedback.textContent = status.configured ? 'Select topics or lessons to download.' : 'Optional native service unavailable.';
          } catch (error) {
            renderTransfer(true);
            if (!submittingDownload && !status?.active) feedback.textContent = error.message;
          }
        };
        let nativePolling = false;
        const pollNative = async () => {
          if (nativePolling || document.hidden) return;
          nativePolling = true;
          const controller = new AbortController();
          const timeout = setTimeout(() => controller.abort(), 5000);
          try {
            await refreshStatus(await get(null, controller.signal));
          } catch (_) {
            if (status?.active) renderTransfer(true);
          } finally {
            clearTimeout(timeout);
            nativePolling = false;
          }
        };
        if (nativeInitial.get(sid)) refreshStatus(nativeInitial.get(sid));
        pollNative();
        setInterval(pollNative, 2000);
        const invalidate = () => {
          reviewed = null; download.hidden = true; save.hidden = true; estimate.textContent = '';
          count.textContent = chosen.size+' selected';
        };
        const render = (items, label) => {
          topics.replaceChildren();
          panel.querySelector('[data-kolibri-topic]').textContent = label || '';
          for (const item of items) {
            const row = document.createElement('div');
            const checkbox = document.createElement('input'); checkbox.type='checkbox';
            checkbox.checked=chosen.has(item.node_id);
            checkbox.setAttribute('aria-label','Select '+item.title);
            checkbox.addEventListener('change',()=>{if(allowFull){chosen.delete(root.channel.root_id);allowFull=false;} checkbox.checked?chosen.add(item.node_id):chosen.delete(item.node_id); invalidate();});
            const text = document.createElement(item.kind === 'topic' ? 'button' : 'span');
            text.textContent=item.title;
            if (item.kind === 'topic') {
              text.type='button'; text.className='button';
              text.addEventListener('click',async()=>{text.disabled=true; working=true; selectionLoading.hidden=false; feedback.textContent='Loading topics…'; try { render((await get(item.node_id)).children,item.title); feedback.textContent=''; } catch(e){feedback.textContent=e.message;} finally{text.disabled=false; working=false; selectionLoading.hidden=true;}});
            }
            row.append(checkbox,text); topics.append(row);
          }
          count.textContent=chosen.size+' selected';
        };
        panel.querySelector('[data-kolibri-root]').addEventListener('click',()=>{if (root) render(root.children,root.channel.name);});
        panel.querySelector('[data-kolibri-full]').addEventListener('click',()=>{
          if (!root || !confirm('Select the entire channel? Review the full estimated size before confirming a download.')) return;
          chosen.clear(); chosen.add(root.channel.root_id); allowFull=true; invalidate();
        });
        const planButton = panel.querySelector('[data-kolibri-plan]');
        planButton.addEventListener('click',async()=>{
          const selectionKey = JSON.stringify([[...chosen],allowFull]);
          planButton.disabled = true;
          estimateLoading.hidden=false;
          download.hidden = save.hidden = true;
          estimate.textContent = 'Calculating selection estimate…';
          try {
            const result=await post('plan',{nodes:[...chosen],allow_full:allowFull});
            if (selectionKey !== JSON.stringify([[...chosen],allowFull])) return;
            reviewed=result;
            const delta = reviewed.net_change_bytes;
            estimate.textContent = [
              'Installed '+size(reviewed.installed_bytes),
              'Selected '+size(reviewed.total_bytes),
              'Net change '+(delta < 0 ? '−' : '+')+size(Math.abs(delta)),
              'Potential reuse '+size(reviewed.reusable_bytes),
              'Estimated download '+size(reviewed.network_estimate_bytes),
              (reviewed.direct_lifecycle ? 'Temporary metadata staging ' : 'Additional staging (independent copy) ')+size(reviewed.staging_bytes),
              ...(reviewed.direct_lifecycle ? ['Additional library storage '+size(reviewed.additional_storage_bytes)] : []),
              reviewed.resources+' resources', reviewed.licenses.join(', ')
            ].join(' · ');
            download.hidden=reviewed.missing_license_count!==0;
            save.hidden=updating || reviewed.missing_license_count!==0;
            if (reviewed.missing_license_count) feedback.textContent='Selection contains resources without license metadata.';
          } catch(e){estimate.textContent=e.message;}
          finally {planButton.disabled=false; estimateLoading.hidden=true;}
        });
        save.addEventListener('click',async()=>{
          if (!reviewed || !confirm('Save this reviewed scope for batch download? Confirm publisher terms.')) return;
          try { await post('save-selection',{nodes:[...chosen],allow_full:allowFull,total_bytes:reviewed.total_bytes,metadata_sha256:reviewed.metadata_sha256,acknowledge_rights:true}); selector.hidden=true; feedback.textContent='Selection saved for batch download.'; } catch(e){feedback.textContent=e.message;}
        });
        download.addEventListener('click',async()=>{
          if (submittingDownload || working || !reviewed || planButton.disabled || !confirm(reviewed.direct_lifecycle && (editingTopics || updating) ?
            'Apply this reviewed native selection? Changes are applied in place; the reader may be temporarily unavailable and offline rollback is not guaranteed. Confirm publisher terms.' :
            'Download this reviewed selection? Confirm you accept the publisher terms.')) return;
          submittingDownload = true;
          const controls = [...selector.querySelectorAll('button, input'), ...panel.querySelectorAll('[data-kolibri-action]')];
          const disabledBefore = controls.map(control => control.disabled);
          controls.forEach(control => { control.disabled = true; });
          const pendingLabel = updating ? 'Applying selection…' : 'Preparing download…';
          downloadLoading.setAttribute('aria-label', pendingLabel);
          downloadLoading.hidden = false;
          download.textContent = pendingLabel;
          feedback.textContent = pendingLabel;
          let queued = false;
          try {
            await post(editingTopics?'edit-topics':updating?'download-update':'download',{nodes:[...chosen],allow_full:allowFull,total_bytes:reviewed.total_bytes,
              metadata_sha256:reviewed.metadata_sha256,acknowledge_rights:true});
            queued = true;
            selector.hidden=true;
            feedback.textContent=updating ? 'Selection update queued.' : 'Download queued.';
          } catch(e){feedback.textContent=e.message;}
          finally {
            submittingDownload = false;
            downloadLoading.hidden = true;
            download.textContent = selectionActionLabel();
            controls.forEach((control,i) => { control.disabled = disabledBefore[i]; });
          }
          if (queued) await refreshStatus();
        });
        for (const button of panel.querySelectorAll('[data-kolibri-action]')) button.addEventListener('click',async()=>{
          working=true; button.disabled=true;
          try {
            const action=button.dataset.kolibriAction;
            if (action==='select' || action==='update' || action==='topics') {
              selectionLoading.hidden=false; feedback.textContent='Loading official channel metadata…';
              if(action==='update') await post('check-update');
              root=await post('refresh'); chosen.clear(); allowFull=false; editingTopics=action==='topics'; updating=editingTopics || action==='update';
              if (updating) {
                if (!editingTopics && root.channel.version<=status.installed.version) {feedback.textContent='No update available.';return;}
                for (const id of status.installed.nodes) chosen.add(id);
                allowFull=status.installed.allow_full;
              }
              download.textContent = selectionActionLabel();
              selector.hidden=false; invalidate(); render(root.children,root.channel.name);
            } else {
              if (action.startsWith('delete') && !confirm('Delete the selected downloaded educational files?')) return;
              if (action==='recover' && !confirm('Restore the previous acknowledged native publications from verified packages?')) return;
              await post(action,{confirm:true});
            }
          } catch(e){feedback.textContent=e.message;}
          finally {working=false; button.disabled=false; selectionLoading.hidden=true; if(selector.hidden)await refreshStatus();}
        });
        card.addEventListener('toggle',()=>{if(card.open)pollNative();});
        document.addEventListener("axiom-kolibri-status", event => {
          if (event.detail.source_id === sid && card.dataset.nativeStatusOwned !== 'true')
            refreshStatus(event.detail.status);
        });
      }
      // One authoritative snapshot for the rendered cards and one mutation
      // lane for catalog-revision-sensitive actions. Downloads themselves
      // remain independent; only short revision-sensitive requests serialize.
      let mutationEpoch = 0;
      window.axiomSourceEpoch = () => mutationEpoch;
      window.axiomMarkSourcesRendered = data => {
        rendered = data;
        for (const source of data.sources || []) {
          const panel = document.getElementById('source-' + source.source_id)?.querySelector('[data-source-rights]');
          if (panel && source.rights) paintRights(panel, source.rights);
        }
      };
      let mutationTail = Promise.resolve();
      let editorBase = null;
      const sourceAt = (data, sid) => data?.sources?.find(source => source.source_id === sid);
      const canonical = value => JSON.stringify(value, (_, item) =>
        item && typeof item === 'object' && !Array.isArray(item)
          ? Object.fromEntries(Object.keys(item).sort().map(key => [key, item[key]])) : item);
      const same = (a, b) => canonical(a) === canonical(b);
      const topology = data => (data.sources || []).map(source => [
        source.source_id, source.configuration?.format || '', source.adapter || '',
        !!source.zim_download, !!source.pdf_download, !!source.configuration?.source_url,
        !!source.publication
      ]).sort((a,b) => a[0].localeCompare(b[0]));
      const groupShape = data => (data.groups || []).map(group => [group.group_id, group.kind, group.name,
        [...(group.source_ids || [])].sort()]).sort((a,b) => canonical(a).localeCompare(canonical(b)));
      const actionIdentity = source => source && {
        configuration: source.configuration, artifact: source.artifact?.sha256 || '',
        verified: !!source.installed_verified, enabled: !!source.publication?.enabled,
        rights: !!source.publication?.requires_rights_acknowledgement,
        replacement: source.replacement ? [source.replacement.state, source.replacement.sha256 || '', source.replacement.review_token || ''] : null
      };
      function acceptSnapshot(data) {
        if (!Number.isInteger(data?.revision) || !Array.isArray(data.sources) ||
            (Number.isInteger(revision) && data.revision < revision)) return false;
        // A different set of cards, lifecycle adapter, or group controls
        // requires explicit structural reconciliation. Do not advance the
        // displayed revision past a topology the DOM does not represent.
        if (!same(topology(rendered), topology(data)) || !same(groupShape(rendered), groupShape(data))) {
          window.axiomHandleStaleSources?.();
          return false;
        }
        window.axiomSetSourceRevision(data.revision);
        return true;
      }
      window.axiomAcceptSourceSnapshot = acceptSnapshot;
      function serializeMutation(run) {
        const result = mutationTail.then(run);
        mutationTail = result.catch(() => {});
        return result;
      }
      async function freshSnapshot(sid) {
        const controller = new AbortController();
        const timer = window.setTimeout(() => controller.abort(), 5000);
        try {
          const response = await axiomFetch('/api/sources', {cache:'no-store', signal:controller.signal});
          if (!response.ok) throw new Error('Current source profiles unavailable. No changes submitted.');
          const data = await axiomResponseJson(response);
          if (sid && !sourceAt(data,sid)) throw new Error('Source was removed. No changes submitted; any unsaved edits are retained.');
          if (!acceptSnapshot(data)) throw new Error('Source list or groupings changed. Reload sources and review before retrying.');
          return data;
        } finally { window.clearTimeout(timer); }
      }
      const revisionConflict = (response, result) => response.status === 409 && /revision changed|catalog changed/i.test(result.error || '');
      async function checkedMutation(url, payload, validate, fallback) {
        return serializeMutation(async () => {
          for (let attempt = 0; attempt < 3; attempt++) {
            const data = await freshSnapshot(payload.source_id);
            const extra = validate(data);
            const response = await acquisitionFetch(url, {method:'POST',
              headers:{...(window.axiomCsrfHeaders?.() || {}),'Content-Type':'application/json'},
              body:JSON.stringify({...payload, ...extra, revision:data.revision})});
            const result = await axiomResponseJson(response);
            if (revisionConflict(response, result) && attempt < 2) continue;
            if (!response.ok) throw acquisitionError(response, result, fallback);
            mutationEpoch++;
            window.axiomSetSourceRevision(result.revision);
            // A mutation succeeded even if the next status poll fails.
            // Never retry an accepted request merely because rendering failed.
            window.axiomRefreshSources?.();
            return result;
          }
        });
      }
      function sourceMutation(url, card, payload, fallback, validateExtra = () => ({})) {
        const sid = card.dataset.sourceId;
        const reviewed = actionIdentity(sourceAt(rendered, sid));
        return checkedMutation(url, {source_id:sid, ...payload}, data => {
          const current = sourceAt(data, sid);
          if (!reviewed || !same(reviewed, actionIdentity(current)))
            throw new Error('This source changed. Review its current status before retrying.');
          return validateExtra(current);
        }, fallback);
      }
      const permissionStatus = Object.fromEntries([["unknown","Unknown / not verified"],["not_requested","Not requested"],["pending","Requested / pending"],["granted","Granted / confirmed permitted"],["conditional","Conditional"],["denied","Denied"],["not_applicable","Not applicable (generic / project artwork)"]]);
      function paintRights(panel, rights) {
        for (const node of panel.querySelectorAll('[data-rights-context]'))
          node.textContent = rights[node.dataset.rightsContext] || 'Unknown';
        const duplicate = rights.recorded_license === rights.values?.content_license;
        panel.querySelector('[data-recorded-license-label]').hidden = panel.querySelector('[data-rights-context="recorded_license"]').hidden = duplicate;
        for (const node of panel.querySelectorAll('[data-rights-value]')) {
          const key = node.dataset.rightsValue, value = rights.values?.[key];
          const text = key === 'permission_status' ? permissionStatus[value] || permissionStatus.unknown : value || 'Unknown / not recorded';
          let href = '';
          if (value && key.endsWith('_url')) {
            try { const url = new URL(value); if (['http:', 'https:'].includes(url.protocol) && !url.username && !url.password) href = url.href; } catch (_) {}
          }
          if (href) {
            const link = document.createElement('a');
            link.href = href; link.rel = 'noreferrer'; link.textContent = text;
            node.replaceChildren(link);
          } else node.textContent = text;
        }
        panel.querySelector('[data-rights-changed]').hidden = !rights.artwork_changed;
      }
      for (const panel of document.querySelectorAll('[data-source-rights]')) {
        const sid = panel.closest('[data-source-id]').dataset.sourceId;
        const editor = panel.querySelector('[data-rights-editor]');
        const message = panel.querySelector('[data-rights-feedback]');
        const edit = panel.querySelector('[data-rights-edit]');
        const file = editor.querySelector('[data-rights-import]');
        let reviewed = null, posting = false;
        const fields = () => Array.from(editor.querySelectorAll('[name]'));
        function populate(values) {
          for (const input of fields()) input.value = values[input.name] ?? (input.name === 'permission_status' ? 'unknown' : '');
        }
        edit.addEventListener('click', async () => {
          if (posting) return;
          edit.disabled = true;
          try {
            reviewed = sourceAt(await freshSnapshot(sid), sid)?.rights;
            if (!reviewed) throw new Error('Permission metadata unavailable.');
            populate(reviewed.values);
            editor.hidden = false;
            message.textContent = '';
            fields()[0].focus();
          } catch (error) { message.textContent = error.message; }
          finally { edit.disabled = false; }
        });
        panel.querySelector('[data-rights-cancel]').addEventListener('click', () => {
          if (posting) return;
          editor.hidden = true; file.value = ''; reviewed = null; message.textContent = ''; edit.focus();
        });
        panel.querySelector('[data-rights-export]').addEventListener('click', async () => {
          try {
            const rights = sourceAt(await freshSnapshot(sid), sid)?.rights;
            if (!rights) throw new Error('Permission metadata unavailable.');
            const blob = new Blob([JSON.stringify({version:1, source_id:sid,
              permissions:{artwork_sha256:rights.artwork_sha256, values:rights.values}}, null, 2)], {type:'application/json'});
            const url = URL.createObjectURL(blob);
            const link = document.createElement('a');
            link.href = url; link.download = sid + '-permissions.json'; link.click();
            setTimeout(() => URL.revokeObjectURL(url), 1000);
          } catch(error) { message.textContent = error.message; }
        });
        file.addEventListener('change', async () => {
          try {
            if (!reviewed || !file.files[0]) return;
            if (file.files[0].size > 16384) throw new Error('Metadata file is too large.');
            const data = JSON.parse(await file.files[0].text());
            const imported = data.permissions;
            if (data.version !== 1 || data.source_id !== sid || imported?.artwork_sha256 !== reviewed.artwork_sha256 ||
                !imported.values || typeof imported.values !== 'object' || Array.isArray(imported.values) ||
                Object.keys(imported.values).some(key => !fields().some(input => input.name === key)) ||
                Object.values(imported.values).some(value => typeof value !== 'string' || value.length > 512 || /[\x00-\x1f]/.test(value)) ||
                ('permission_status' in imported.values && !Object.hasOwn(permissionStatus, imported.values.permission_status)))
              throw new Error('Metadata does not match this source and artwork or contains invalid fields.');
            populate({...reviewed.values, ...imported.values});
            message.textContent = 'Imported into editor. Review and save to apply.';
          } catch(error) { message.textContent = error.message; }
          finally { file.value = ''; }
        });
        editor.addEventListener('submit', async event => {
          event.preventDefault();
          if (posting || !reviewed) return;
          posting = true;
          const save = editor.querySelector('[type="submit"]');
          save.disabled = true; edit.disabled = true;
          try {
            // Save only explicit changes; retain packaged defaults and other overrides.
            const values = Object.fromEntries(fields().map(input => [input.name,input.value]).filter(([key,val]) => val !== (reviewed.values[key] || '')));
            const result = await checkedMutation('/api/source-permissions', {source_id:sid}, data => {
              const current = sourceAt(data,sid);
              if (!current?.rights || !same(reviewed,current.rights))
                throw new Error('Permission metadata or artwork changed. Cancel and reopen to review; no edits were applied.');
              const prior = current.profile?.license_permissions || {};
              const saved = Object.fromEntries(Object.entries(prior.values || {}).filter(([key]) =>
                key.startsWith('content_') || prior.artwork_sha256 === reviewed.artwork_sha256));
              return {permissions:{artwork_sha256:reviewed.artwork_sha256, values:{...saved,...values}}};
            }, 'Could not save permissions');
            paintRights(panel,result.rights);
            editor.hidden = true; reviewed = null; message.textContent = 'License / permissions saved.'; edit.focus();
          } catch(error) { message.textContent = error.message; }
          finally { posting = false; save.disabled = false; edit.disabled = false; }
        });
      }
      const stateKey = 'theaxiom-source-view';
      try {
        const saved = JSON.parse(sessionStorage.getItem(stateKey) || 'null');
        sessionStorage.removeItem(stateKey);
        if (saved) {
          document.querySelectorAll('.source-card').forEach(card => {
            card.open = saved.open.includes(card.dataset.sourceId);
            const organization = card.querySelector('[data-source-organization]');
            if (organization) organization.open = card.open && (saved.organizationOpen || []).includes(card.dataset.sourceId);
            const rights = card.querySelector('[data-source-rights]');
            if (rights) rights.open = card.open && (saved.rightsOpen || []).includes(card.dataset.sourceId);
          });
          document.querySelectorAll("[data-group-select]").forEach(item => { item.checked = (saved.selected || []).includes(item.value); });
          document.getElementById("group-panel").open = !!saved.groupsOpen;
          document.body.classList.toggle('selection-actions-open', !!saved.selectionActionsOpen);
          document.getElementById('mobile-actions-open').setAttribute('aria-expanded', String(!!saved.selectionActionsOpen));
          document.getElementById("source-select-mode").setAttribute("aria-pressed", String(!!saved.selecting));
          requestAnimationFrame(() => window.scrollTo(0, saved.scroll));
        }
      } catch (_) { /* Storage may be disabled. */ }
      function reloadSources() {
        try {
          sessionStorage.setItem(stateKey, JSON.stringify({
            open: Array.from(document.querySelectorAll('.source-card[open]'), card => card.dataset.sourceId),
            organizationOpen: Array.from(document.querySelectorAll('.source-card[open] [data-source-organization][open]'), panel => panel.closest('.source-card').dataset.sourceId),
            rightsOpen: Array.from(document.querySelectorAll('.source-card[open] [data-source-rights][open]'), panel => panel.closest('.source-card').dataset.sourceId),
            scroll: window.scrollY,
            selected: Array.from(document.querySelectorAll("[data-group-select]:checked"), item => item.value),
            groupsOpen: document.getElementById("group-panel").open,
            selectionActionsOpen: document.body.classList.contains('selection-actions-open'),
            selecting: document.getElementById("source-select-mode").getAttribute("aria-pressed") === "true",
            filters: window.axiomSourceFilters?.values()
          }));
        } catch (_) { /* Reload remains available without session storage. */ }
        window.location.reload();
      }

      let lastSourceAction;
      let filteredActionTimer;
      function sourceAction(card, status) {
        window.clearTimeout(filteredActionTimer);
        lastSourceAction = {card, status};
        showFilteredAction();
        return lastSourceAction;
      }
      function finishSourceAction(action) {
        if (lastSourceAction !== action) return;
        action.completed = true;
        window.clearTimeout(filteredActionTimer);
        filteredActionTimer = window.setTimeout(() => {
          if (lastSourceAction !== action) return;
          lastSourceAction = undefined;
          showFilteredAction();
        }, 5000);
      }
      function showFilteredAction() {
        const notice = document.getElementById('filtered-action-feedback');
        const {card, status} = lastSourceAction || {};
        const message = card && (card.hidden || lastSourceAction.completed) && status();
        const text = message ? card.dataset.filterTitle + ' — ' + message : '';
        if (notice.textContent !== text) notice.textContent = text;
        notice.hidden = !text;
      }
      document.addEventListener('axiom-source-filters-changed', showFilteredAction);

      function restoreActionFocus(card, trigger, hadFocus) {
        if (!hadFocus || document.activeElement !== document.body || card.hidden || !card.open) return;
        (trigger.disabled || trigger.hidden ? card.querySelector('.source-header') : trigger).focus({preventScroll: true});
      }

      const groupKind = document.getElementById('group-kind');
      const groupExisting = document.getElementById('group-existing');
      const groupName = document.getElementById('group-name');
      const groupFeedback = document.getElementById('group-feedback');
      const groupChecks = Array.from(document.querySelectorAll('[data-group-select]'));
      const groupButtons = Array.from(document.querySelectorAll('#group-panel button, #source-selection-panel button:not(#source-select-mode)'));
      const selectMode = document.getElementById('source-select-mode');
      const selectAll = document.getElementById('group-select-all');
      const visibleChecks = () => groupChecks.filter(item => !item.closest('.source-row').querySelector('.source-card').hidden);
      let selecting = selectMode.getAttribute('aria-pressed') === 'true';
      let bulkBusy = false;
      const selectedIds = () => selecting ? groupChecks.filter(item => item.checked).map(item => item.value) : [];
      const selectionDialog = document.getElementById('selection-file-dialog');
      const selectionFile = document.getElementById('selection-file');
      const selectionPreset = document.getElementById('selection-preset');
      const selectionFeedback = document.getElementById('selection-file-feedback');
      const selectionMatches = document.getElementById('selection-file-matches');
      const selectionApply = document.getElementById('selection-file-apply');
      const selectionStorage = document.getElementById('selection-storage-summary');
      const selectionCapacity = document.getElementById('selection-storage-capacity');
      let matchedSelection = [];
      async function selectionRequest(payload) {
        const response = await axiomFetch('/api/library-selection', {
          method: 'POST',
          headers: {...(window.axiomCsrfHeaders?.() || {}), 'Content-Type':'application/json'},
          body: JSON.stringify(payload)
        });
        const data = await axiomResponseJson(response);
        if (!response.ok) throw new Error(data.error || 'Selection request failed.');
        return data;
      }
      for (const id of ['selection-file-open', 'selection-file-menu']) {
        document.getElementById(id).addEventListener('click', () => selectionDialog.showModal());
      }
      selectionFile.addEventListener('change', () => {
        const file = selectionFile.files[0];
        selectionFile.value = '';
        if (!file) return;
        selectionPreset.value = '';
        reviewSelection(async () => {
          if (file.size > 15000) throw new Error('Selection file is too large.');
          const manifest = JSON.parse(await file.text());
          return manifest?.kind === 'axiom-local-transfer' ? {transfer_preview: manifest} : {manifest};
        });
      });
      selectionPreset.addEventListener('change', () => {
        const preset = selectionPreset.value;
        reviewSelection(() => preset ? {preset} : null);
      });
      async function reviewSelection(getPayload) {
        selectionMatches.replaceChildren();
        selectionStorage.textContent = selectionCapacity.textContent = '';
        matchedSelection = [];
        selectionApply.disabled = true;
        selectionFile.disabled = selectionPreset.disabled = true;
        selectionFeedback.textContent = 'Checking this catalog…';
        try {
          const payload = await getPayload();
          if (!payload) {
            selectionFeedback.textContent = '';
            return;
          }
          let result = await selectionRequest(payload);
          if (result.transfer_artifacts) {
            const labels = {new_source: 'New source ID', source_exists: 'Local source ID already configured',
              matching_record: 'Matching local verification record',
              conflicting_record: 'Conflicting local verification record'};
            for (const artifact of result.transfer_artifacts) {
              const row = document.createElement('li');
              row.textContent = [artifact.title, labels[artifact.state], artifact.language, artifact.edition, artifact.filename,
                previewSize(artifact.bytes), 'SHA-256 ' + artifact.sha256,
                artifact.license ? 'License: ' + artifact.license : 'Rights not recorded',
                artifact.provenance ? 'Provenance: ' + artifact.provenance : ''].filter(Boolean).join(' · ');
              selectionMatches.append(row);
            }
            selectionFeedback.textContent = 'Transfer manifest reviewed. File verification and import require separate steps.';
            selectionStorage.textContent = 'Declared total size: ' +
              previewSize(result.transfer_artifacts.reduce((sum, artifact) => sum + artifact.bytes, 0));
            return;
          }
          if (result.storage.capacity.state === 'pending') {
            await new Promise(resolve => window.setTimeout(resolve, 600));
            result = await selectionRequest(payload);
          }
          const labels = {match: 'Matches this catalog', different: 'Edition, language, or format differs',
            missing: 'Source ID absent from this catalog', planned: 'No supported format configured'};
          if (payload.preset) labels.match = 'Configured source';
          const plans = new Map(result.storage.sources.map(source => [source.source_id, source]));
          for (const item of result.sources) {
            const row = document.createElement('li');
            const choice = [item.format?.toUpperCase(), item.language, item.edition].filter(Boolean).join(' / ');
            const local = item.local_choice;
            const localChoice = local ? [local.format.toUpperCase(), local.language, local.edition].filter(Boolean).join(' / ') : '';
            const plan = plans.get(item.source_id);
            row.textContent = [item.title || item.source_id, labels[item.state],
              local ? 'Requested ' + choice : choice, local ? 'Local ' + localChoice : '',
              item.license ? 'License: ' + item.license : 'Rights not recorded',
              plan && plan.state !== 'estimated' ? storagePlanNote(plan.state) : '',
              plan?.format === 'zim' && plan.state !== 'unsupported' ? 'Reading requires Kiwix' : ''
            ].filter(Boolean).join(' · ');
            selectionMatches.append(row);
          }
          selectionFeedback.textContent = result.sources.length ? 'Reviewed ' + result.sources.length + ' source choices.' :
            'No sources with a configured size within the lightweight limit.';
          if (result.revision !== revision) {
            selectionFeedback.textContent += ' The catalog changed. Reload before selecting matches.';
            return;
          }
          matchedSelection = result.sources.filter(item => item.state === 'match').map(item => item.source_id);
          selectionApply.disabled = !matchedSelection.length;
          if (matchedSelection.length) {
            selectionStorage.textContent = formatEstimates(result.storage.sources);
            selectionCapacity.textContent = capacitySummary(result.storage.capacity);
          }
        } catch (error) {
          selectionFeedback.textContent = error.message;
        } finally {
          selectionFile.disabled = selectionPreset.disabled = false;
        }
      }
      selectionApply.addEventListener('click', () => {
        if (bulkBusy || !matchedSelection.length) return;
        const matches = new Set(matchedSelection);
        for (const checkbox of groupChecks) checkbox.checked = matches.has(checkbox.value);
        selecting = true;
        selectionMode();
        selectionDialog.close();
        selectMode.focus();
        feedback.textContent = 'Selected ' + matchedSelection.length + ' matching sources. Review storage to plan an acquisition.';
      });
      async function exportSelection(transfer) {
        try {
          const payload = {revision, source_ids: selectedIds()};
          if (transfer) payload.transfer_manifest = true;
          const manifest = (await selectionRequest(payload)).manifest;
          const url = URL.createObjectURL(new Blob([JSON.stringify(manifest)], {type:'application/json'}));
          const link = document.createElement('a');
          link.href = url;
          link.download = transfer ? 'axiom-transfer-manifest.json' : 'axiom-library-selection.json';
          link.click();
          window.setTimeout(() => URL.revokeObjectURL(url), 1000);
        } catch (error) {
          feedback.textContent = error.message;
        }
      }
      document.getElementById('selection-export').addEventListener('click', () => exportSelection(false));
      document.getElementById('transfer-export').addEventListener('click', () => exportSelection(true));
      const previewButton = document.getElementById('bulk-preview');
      const preview = document.getElementById('bulk-preview-result');
      const previewDetails = document.getElementById('bulk-preview-details');
      const moreActions = document.getElementById('bulk-more-actions');
      function closePreview() {
        preview.hidden = true;
        previewButton.setAttribute('aria-expanded', 'false');
        previewIds = '';
      }
      const previewSummary = document.getElementById('bulk-preview-summary');
      const previewCapacity = document.getElementById('bulk-preview-capacity');
      const previewSources = document.getElementById('bulk-preview-sources');
      let previewIds = '', previewRequest = 0, previewRevision;
      function previewSize(bytes) {
        if (!Number.isSafeInteger(bytes) || bytes < 0) return 'unknown';
        const units = ['B', 'kB', 'MB', 'GB', 'TB', 'PB'];
        let unit = 0;
        while (bytes >= 1000 && unit < units.length - 1) {
          bytes /= 1000;
          unit++;
        }
        return bytes.toLocaleString(undefined, {maximumFractionDigits: 2}) + ' ' + units[unit];
      }
      const previewFields = [
        ['Transfer', 'transfer_bytes'], ['Installed', 'installed_bytes'],
        ['Staging', 'staging_bytes'], ['Peak', 'peak_bytes']
      ];
      function estimateSummary(estimates, fields = previewFields) {
        return fields.map(([label, field]) => {
          const known = estimates.map(source => source[field]).filter(Number.isSafeInteger);
          const unknown = estimates.length - known.length;
          if (!known.length) return label + ' unknown';
          return label + ' ' + previewSize(known.reduce((sum, bytes) => sum + bytes, 0)) +
            (unknown ? ' + ' + unknown + ' unknown' : '');
        }).join(' · ');
      }
      function formatEstimates(sources) {
        const zim = sources.filter(source => ['zim', 'pmtiles', 'json', 'csv', 'zip'].includes(source.format) && source.state !== 'unsupported');
        const documents = sources.filter(source => ['pdf', 'epub'].includes(source.format) && source.state !== 'unsupported');
        const estimates = [];
        if (zim.length) estimates.push('Map and ZIM archives · ' + estimateSummary(zim));
        if (documents.length) {
          const configured = documents.filter(source => source.state === 'estimated');
          if (configured.length) estimates.push('PDF and EPUB · ' + estimateSummary(configured));
          const unavailable = documents.length - configured.length;
          if (unavailable) estimates.push(unavailable + ' PDF or EPUB source(s) lack a usable download configuration');
        }
        return estimates.join(' · ') || 'No supported sources to estimate.';
      }
      function capacitySummary(capacity) {
        return {
          fits: 'Enough space to start.',
          fits_with_unknown_sizes: 'Enough space using the maximum sizes for unknown downloads.',
          insufficient: 'Insufficient space for the staging estimate and configured reserve.',
          uncertain: 'Some staging sizes are unknown.',
          pending: 'Storage capacity check still pending. Preview again to refresh.',
          unavailable: 'Current storage capacity is unavailable.'
        }[capacity.state] || '';
      }
      function capacityDetails(capacity) {
        const upperBound = Number.isSafeInteger(capacity.staging_upper_bound_bytes) ?
          ' Staging could use up to ' + previewSize(capacity.staging_upper_bound_bytes) + '.' : '';
        return Number.isSafeInteger(capacity.available_bytes) ?
          previewSize(capacity.available_bytes) + ' available for staging after the ' +
            previewSize(capacity.reserve_bytes) + ' reserve.' + upperBound : upperBound;
      }
      function storagePlanNote(state) {
        return {
          unsupported: 'Outside the storage preview',
          unavailable: 'Estimate unavailable',
          upload_required: 'Choose a local file to upload',
          invalid_download_url: 'Requires a direct HTTPS download URL',
          over_size_limit: 'Configured size exceeds the document download limit',
          review_replacement: 'Review the replacement before estimating',
          installed: 'Already recorded as installed'
        }[state] || '';
      }
      const queueButton = document.getElementById('bulk-queue');
      const queueFeedback = document.getElementById('bulk-queue-feedback');
      let batchJobIds = [];
      let completedBatch = false;
      window.axiomHandleStaleSources = () => {
        if (feedback.querySelector('[data-reload-sources]')) return;
        const reload = document.createElement('button');
        reload.type = 'button';
        reload.className = 'button';
        reload.dataset.reloadSources = 'true';
        reload.textContent = 'Reload sources';
        reload.addEventListener('click', reloadSources);
        feedback.replaceChildren('Source profiles changed. ', reload);
      };
      const queueStates = {
        queued: 'Waiting to download', running: 'Downloading', failed: 'Batch download failed',
        cancelled: 'Batch download cancelled', interrupted: 'Batch download interrupted'
      };
      async function batchRequest(payload) {
        const response = await axiomFetch('/api/acquisition-batch', {
          method: 'POST',
          headers: {...(window.axiomCsrfHeaders?.() || {}), 'Content-Type':'application/json'},
          body: JSON.stringify(payload)
        });
        const result = await axiomResponseJson(response);
        if (!response.ok) throw new Error(result.error || 'Batch request failed.');
        return result;
      }
      async function loadQueue() {
        try {
          const response = await axiomFetch('/api/acquisition-batch', {cache: 'no-store'});
          if (!response.ok) return;
          const {jobs, document_retries: documentRetries} = await axiomResponseJson(response);
          if (!Array.isArray(jobs)) return;
          if (batchJobIds.length) {
            const watchedJobs = jobs.filter(job => batchJobIds.includes(job.id));
            completedBatch = watchedJobs.length === batchJobIds.length &&
              watchedJobs.every(job => !['queued', 'running'].includes(job.state)) &&
              watchedJobs.some(job => job.state === 'completed');
          }
          const latest = new Map();
          for (const job of jobs) {
            if (!latest.has(job.source_id)) latest.set(job.source_id, job);
          }
          for (const card of document.querySelectorAll('.source-card')) {
            const job = latest.get(card.dataset.sourceId);
            const badge = card.querySelector('[data-batch-status]');
            const cancel = card.querySelector('[data-batch-cancel]');
            const detail = card.querySelector('[data-batch-feedback]');
            const retry = documentRetries?.[card.dataset.sourceId];
            const deleting = ['delete-files','remove-source'].includes(job?.operation);
            const pendingDeletion = deleting && ['queued','running'].includes(job.state);
            const indicator = card.querySelector('[data-deletion-busy]');
            if (indicator && card.dataset.deletePosting !== 'true') indicator.hidden = !pendingDeletion;
            card.dataset.deletionPending = String(!!pendingDeletion);
            const label = deleting ? (pendingDeletion ? 'Deleting…' : job.state === 'completed' ? (job.operation === 'remove-source' ? 'Source removed' : 'Files deleted') : 'Deletion incomplete') :
              job?.stop && job.state === 'running' ? 'Stopping batch download' :
              retry ? (retry.state === 'retrying' ? 'Waiting to retry' : 'Downloading') +
                ' · automatic retry ' + retry.automatic_retry_count + ' of 3' : queueStates[job?.state] || '';
            if (badge.textContent !== label) badge.textContent = label;
            badge.hidden = !label;
            cancel.hidden = deleting || !job || !!job.stop || !['queued', 'running'].includes(job.state);
            cancel.dataset.jobId = job?.id || '';
            const message = detail.dataset.error || (label ? job?.detail || '' : '');
            detail.hidden = !message;
            if (detail.textContent !== message) detail.textContent = message;
          }
        } catch (_) { /* Keep the last queue status available on each card. */ }
      }
      document.querySelectorAll('[data-batch-cancel]').forEach(button => {
        button.addEventListener('click', async () => {
          const card = button.closest('.source-card');
          const detail = card.querySelector('[data-batch-feedback]');
          button.disabled = true;
          delete detail.dataset.error;
          try {
            await batchRequest({cancel: button.dataset.jobId});
            await loadQueue();
          } catch (error) {
            detail.dataset.error = detail.textContent = error.message;
            detail.hidden = false;
          } finally {
            button.disabled = false;
          }
        });
      });
      loadQueue();
      window.setInterval(loadQueue, 3000);
      queueButton.addEventListener('click', async () => {
        const ids = selectedIds();
        if (!ids.length || ids.join(',') !== previewIds || queueButton.disabled) return;
        queueButton.disabled = true;
        try {
          const result = await batchRequest({revision: previewRevision, source_ids: ids, confirm: true});
          batchJobIds = result.job_ids;
          completedBatch = false;
          if (previewIds === ids.join(',')) {
            closePreview();
            previewButton.focus();
          }
          queueFeedback.textContent = 'Downloads submitted. Follow progress on the source cards.';
          await loadQueue();
        } catch (error) {
          queueFeedback.textContent = error.message;
        } finally {
          queueButton.disabled = false;
        }
      });
      previewButton.addEventListener('click', async () => {
        if (!preview.hidden) {
          closePreview();
          return;
        }
        const ids = selectedIds();
        const selection = ids.join(',');
        const requestId = ++previewRequest;
        const requestedRevision = revision;
        const current = () => previewIds === selection && previewRequest === requestId;
        previewIds = selection;
        previewRevision = requestedRevision;
        preview.hidden = false;
        previewButton.setAttribute('aria-expanded', 'true');
        previewDetails.hidden = true;
        previewDetails.open = false;
        previewSummary.textContent = 'Calculating estimates…';
        queueButton.hidden = true;
        queueFeedback.textContent = '';
        previewCapacity.textContent = '';
        previewSources.replaceChildren();
        async function requestPreview() {
          const response = await axiomFetch('/api/acquisition-preview', {
            method: 'POST',
            headers: {...(window.axiomCsrfHeaders?.() || {}), 'Content-Type':'application/json'},
            body: JSON.stringify({revision: requestedRevision, source_ids: ids})
          });
          const result = await axiomResponseJson(response);
          if (!response.ok) throw new Error(result.error || 'Storage preview unavailable.');
          return result;
        }
        try {
          let result = await requestPreview();
          if (!current()) return;
          if (result.capacity?.state === 'pending') {
            await new Promise(resolve => window.setTimeout(resolve, 600));
            if (!current()) return;
            result = await requestPreview();
            if (!current()) return;
          }
          const estimates = result.sources.filter(source => source.state === 'estimated');
          previewSummary.textContent = estimates.length ?
            estimates.length + (estimates.length === 1 ? ' download · ' : ' downloads · ') +
            estimateSummary(estimates, [['Transfer', 'transfer_bytes']]) :
            'No selected sources have a download estimate.';
          queueButton.hidden = !['fits', 'fits_with_unknown_sizes'].includes(result.capacity?.state) ||
            !result.sources.every(source => source.state === 'estimated');
          previewCapacity.textContent = estimates.length !== result.sources.length ?
            'Review the unavailable downloads in Storage details.' : capacitySummary(result.capacity);
          document.getElementById('bulk-preview-storage').textContent = [
            capacityDetails(result.capacity),
            estimates.length ? estimateSummary(estimates, previewFields.slice(1)) : ''
          ].filter(Boolean).join(' ');
          previewDetails.hidden = false;
          for (const source of result.sources) {
            const row = document.createElement('li');
            row.textContent = source.title + ' · ' + (storagePlanNote(source.state) ||
              previewFields.map(([label, field]) => label + ' ' + previewSize(source[field])).join(' · '));
            previewSources.append(row);
          }
        } catch (error) {
          if (current()) previewSummary.textContent = error.message;
        }
      });
      function selectionMode() {
        selectMode.textContent = selecting ? 'Cancel selection' : 'Select';
        if (!selecting) {
          document.body.classList.remove('selection-actions-open');
          document.getElementById('mobile-actions-open').setAttribute('aria-expanded', 'false');
        }
        selectMode.setAttribute('aria-pressed', String(selecting));
        groupChecks.forEach(item => {
          item.closest('.group-select').hidden = !selecting;
          if (!selecting) item.checked = false;
        });
        document.getElementById('select-all-label').hidden = !selecting;
        document.getElementById('selection-file-open').hidden = !selecting;
        document.getElementById('group-count').hidden = !selecting;

        groupControls();
      }
      selectMode.addEventListener('click', () => {
        if (bulkBusy) return;
        selecting = !selecting;
        selectionMode();
      });
      function bulkPublicationEligible(action, ids) {
        return ids.length > 0 && ids.every(id => {
          const card = groupChecks.find(item => item.value === id)?.closest('.source-row').querySelector('.source-card');
          const toggle = card?.querySelector('[data-field="publication-toggle"]');
          if (!toggle || toggle.disabled || toggle.dataset.posting || card.dataset.filterPublication === 'unknown') return false;
          return action === 'publish'
            ? card.dataset.filterPublication === 'unpublished' && toggle.dataset.enabled === 'false'
            : card.dataset.filterPublication === 'published' && toggle.dataset.enabled === 'true';
        });
      }
      function groupControls() {
        const kind = groupKind.value, ids = selectedIds();
        if (previewIds !== ids.join(',')) closePreview();
        const visible = visibleChecks();
        const checkedVisible = visible.filter(item => item.checked).length;
        const hiddenSelected = ids.length - checkedVisible;
        selectAll.checked = visible.length > 0 && checkedVisible === visible.length;
        selectAll.indeterminate = !selectAll.checked && ids.length > 0;
        selectAll.disabled = bulkBusy || (!visible.length && !ids.length);
        document.getElementById('source-selection-panel').classList.toggle('has-selection', !!ids.length);
        document.getElementById('bulk-selection').hidden = !ids.length;
        document.getElementById('selection-file-open').hidden = !selecting || !!ids.length;
        if (!ids.length) {
          moreActions.open = false;
          queueFeedback.textContent = '';
        }
        document.getElementById('bulk-group-actions').hidden = !ids.length;
        document.getElementById('bulk-group-fields').hidden = !ids.length;
        const canPublish = bulkPublicationEligible('publish', ids);
        const canUnpublish = bulkPublicationEligible('unpublish', ids);
        for (const action of ['publish','unpublish']) {
          const button = document.getElementById('bulk-' + action);
          const eligible = action === 'publish' ? canPublish : canUnpublish;
          button.disabled = bulkBusy || !eligible;
          button.classList.toggle('primary-action', eligible);
          button.hidden = !eligible && (canPublish || canUnpublish);
          button.title = eligible ? '' : action === 'publish'
            ? 'All selected sources must be unpublished and ready to publish.'
            : 'All selected sources must be published.';
        }
        const blockedByPublication = ids.some(id => {
          const card = groupChecks.find(item => item.value === id).closest('.source-row').querySelector('.source-card');
          const published = card.querySelector('[data-field="publication-toggle"]')?.dataset.enabled === 'true';
          return published && !card.querySelector('[data-zim-replacement="download"]:not([hidden])');
        });
        previewButton.disabled = bulkBusy || !ids.length || blockedByPublication;
        previewButton.classList.toggle('primary-action', !previewButton.disabled &&
          !canPublish && !canUnpublish);
        document.getElementById('bulk-action-note').textContent = blockedByPublication ?
          'Unpublish selected sources before downloading them again.' :
          ids.length && !canPublish && !canUnpublish ?
            'Publish and Unpublish require all selected sources to be eligible for the same action.' : '';
        if (blockedByPublication && !preview.hidden) closePreview();
        document.getElementById('bulk-remove').disabled = bulkBusy || !ids.length;
        for (const option of groupExisting.options) {
          option.hidden = !!option.dataset.kind && option.dataset.kind !== kind;
          option.disabled = option.hidden;
        }
        for (const option of groupExisting.options) if (option.disabled) option.selected = false;
        const mobileSelection = document.getElementById('mobile-selection');
        mobileSelection.hidden = !selecting;
        document.getElementById('mobile-selection-done').disabled = bulkBusy;
        document.getElementById('select-all-text').textContent = 'Select all ' + visible.length;
        document.getElementById('group-count').textContent = ids.length + ' of ' + groupChecks.length + ' sources selected' + (hiddenSelected ? ' (' + hiddenSelected + ' hidden by filters)' : '');
        document.getElementById('group-defaults').hidden = true;
        document.getElementById('group-create-assign').hidden = kind !== 'tags';
        groupName.closest('.editor-wide').hidden = kind !== 'tags';
        for (const action of ['rename','delete','assign','unassign']) {
          document.getElementById('group-' + action).disabled = bulkBusy || !groupExisting.selectedOptions.length || !ids.length;
        }
        document.getElementById('group-replace').disabled = bulkBusy || !ids.length;
        document.getElementById('group-create-assign').disabled = !ids.length;
      }
      groupChecks.forEach(item => {
        item.addEventListener('click', event => event.stopPropagation());
        item.addEventListener('change', groupControls);
      });
      groupKind.addEventListener('change', () => { groupExisting.value = ''; groupControls(); });
      groupExisting.addEventListener('change', groupControls);
      selectAll.addEventListener('change', () => {
        if (bulkBusy) { groupControls(); return; }
        if (selectAll.checked && visibleChecks().length) {
          visibleChecks().forEach(item => { item.checked = true; });
        } else {
          groupChecks.forEach(item => { item.checked = false; });
        }
        groupControls();
      });
      function groupId() {
        const base = groupName.value.normalize('NFKD').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0,50).replace(/-$/,'') || 'group';
        const used = new Set(Array.from(groupExisting.options).filter(o => o.dataset.kind === groupKind.value).map(o => o.value));
        let id = base;
        for (let n = 2; used.has(id); n++) id = base + '-' + n;
        return id;
      }
      async function groupPost(payload, currentRevision) {
        const response = await axiomFetch('/api/groups', {method:'POST', headers:{...((typeof window !== 'undefined' && window.axiomCsrfHeaders?.()) || {}),'Content-Type':'application/json'},
          body:JSON.stringify({...payload, revision:currentRevision})});
        const result = await axiomResponseJson(response);
        if (!response.ok) throw new Error(result.error || 'Group change failed');
        return result;
      }
      for (const panel of document.querySelectorAll('[data-source-organization]')) {
        const card = panel.closest('.source-card'), sid = card.dataset.sourceId;
        const feedback = panel.querySelector('[data-membership-feedback]');
        let posting = false;
        let activePicker = null;
        function closePicker(restoreFocus = false) {
          if (!activePicker) return;
          const {toggle, picker} = activePicker;
          picker.hidden = true;
          toggle.setAttribute('aria-expanded', 'false');
          activePicker = null;
          if (restoreFocus) toggle.focus();
        }
        panel.addEventListener('toggle', () => { if (!panel.open) closePicker(); });
        card.addEventListener('toggle', () => { if (!card.open) { closePicker(); panel.open = false; } });
        panel.addEventListener('keydown', event => {
          if (event.key === 'Escape' && activePicker && activePicker.picker.contains(event.target)) {
            event.preventDefault();
            event.stopPropagation();
            closePicker(true);
          }
        });
        async function mutate(payload) {
          if (posting) return;
          posting = true;
          panel.querySelectorAll('button,input').forEach(el => el.disabled = true);
          try {
            await serializeMutation(async () => {
              const snapshot = await freshSnapshot(sid);
              const result = await groupPost(payload, snapshot.revision);
              mutationEpoch++;
              window.axiomSetSourceRevision(result.revision);
              reloadSources();
            });
          } catch (error) {
            feedback.textContent = error.message;
            posting = false;
            panel.querySelectorAll('button,input').forEach(el => el.disabled = false);
          }
        }
        for (const section of panel.querySelectorAll('[data-source-membership]')) {
          const kind = section.dataset.sourceMembership;
          const options = section.querySelector('[data-membership-options]');
          const search = section.querySelector('[data-membership-search]');
          const picker = section.querySelector('.membership-picker-content');
          const toggle = section.querySelector('[data-membership-toggle]');
          const empty = section.querySelector('[data-membership-empty]');
          const name = section.querySelector('[data-membership-name]');
          function renderOptions() {
            options.replaceChildren();
            const query = search.value.trim().toLowerCase();
            const matches = (rendered.groups || []).filter(g => g.kind === kind && !g.source_ids.includes(sid) &&
              g.name.toLowerCase().includes(query)).sort((a,b) => a.name.localeCompare(b.name));
            for (const group of matches) {
              const button = document.createElement('button');
              button.type = 'button'; button.className = 'membership-result'; button.textContent = group.name;
              button.onclick = () => mutate({operation:'add-members',kind,group_id:group.group_id,source_ids:[sid]});
              const row = document.createElement('li'); row.append(button); options.append(row);
            }
            empty.hidden = matches.length !== 0;
            empty.textContent = query ? 'No matching unassigned groups.' : 'No unassigned groups.';
          }
          section.querySelectorAll('[data-membership-remove]').forEach(button => {
            button.onclick = () => mutate({operation:'remove-members',kind,group_id:button.dataset.membershipRemove,source_ids:[sid]});
          });
          toggle.addEventListener('click', () => {
            if (activePicker?.picker === picker) { closePicker(true); return; }
            closePicker();
            activePicker = {toggle, picker};
            toggle.setAttribute('aria-expanded', 'true');
            picker.hidden = false;
            renderOptions();
            search.focus();
          });
          search.addEventListener('input',renderOptions);
          search.addEventListener('keydown', event => {
            if (event.key === 'ArrowDown') {
              const first = options.querySelector('button');
              if (first) { event.preventDefault(); first.focus(); }
            }
          });
          options.addEventListener('keydown', event => {
            if (!['ArrowDown','ArrowUp'].includes(event.key)) return;
            const buttons = Array.from(options.querySelectorAll('button'));
            const index = buttons.indexOf(event.target);
            if (index < 0) return;
            event.preventDefault();
            if (event.key === 'ArrowUp' && index === 0) search.focus();
            else buttons[Math.max(0, Math.min(buttons.length - 1, index + (event.key === 'ArrowDown' ? 1 : -1)))].focus();
          });
          section.querySelector('[data-membership-create]').onclick = () => {
            const value = name.value.trim();
            if (!value) { feedback.textContent = 'Enter a name.'; return; }
            const existing = (rendered.groups || []).find(g => g.kind === kind && g.name.toLowerCase() === value.toLowerCase());
            if (existing) {
              if (existing.source_ids.includes(sid)) { feedback.textContent = 'Already assigned.'; return; }
              mutate({operation:'add-members',kind,group_id:existing.group_id,source_ids:[sid]});
              return;
            }
            const base = value.normalize('NFKD').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'').slice(0,50).replace(/-$/,'') || 'group';
            const used = new Set((rendered.groups || []).filter(g => g.kind === kind).map(g => g.group_id));
            let group_id = base;
            for (let n=2;used.has(group_id);n++) group_id = base+'-'+n;
            mutate({operation:'create-and-assign',kind,group_id,name:value,source_ids:[sid]});
          };
        }
      }
      async function groupChange(operation) {
        if (bulkBusy) return;
        const kind = groupKind.value, ids = selectedIds(), name = groupName.value.trim();
        let payload = {operation, kind, group_id:groupExisting.value};
        if (operation === 'create' || operation === 'create-assign') {
          if (!name) { groupFeedback.textContent = 'Enter a group name.'; return; }
          payload = {operation:'create', kind, group_id:groupId(), name};
        } else if (operation === 'initialize-categories') payload = {operation, kind:'categories', group_id:'defaults'};
        else if (operation === 'rename') {
          if (!name) { groupFeedback.textContent = 'Enter a new name.'; return; }
          payload.name = name;
        } else if (operation === 'delete') {
          if (!window.confirm('Delete this group? Sources and installed files will be retained.')) return;
        } else if (operation.startsWith('bulk-')) {
          const group_ids = Array.from(groupExisting.selectedOptions, option => option.value);
          if (operation === 'bulk-replace' && !window.confirm('Replace all ' + kind + ' memberships for ' + ids.length + ' selected sources with ' + group_ids.length + ' chosen groupings? Other grouping types are preserved.')) return;
          payload = {operation,kind,group_id:'bulk',group_ids,source_ids:ids};
        } else payload.source_ids = ids;
        bulkBusy = true;
        selectAll.disabled = true;
        selectMode.disabled = true;
        groupChecks.forEach(item => item.disabled = true);
        groupButtons.forEach(button => { button.disabled = true; });
        try {
          const result = await groupPost(payload, revision);
          if (operation === 'create-assign') {
            try {
              await groupPost({operation:'add-members',kind,group_id:payload.group_id,source_ids:ids}, result.revision);
            } catch (error) {
              window.alert('Tag created, but assignment failed. Reload and select the tag to retry: ' + error.message);
            }
          }
          reloadSources();
        } catch (error) { groupFeedback.textContent = error.message; }
        finally { bulkBusy = false; selectMode.disabled = false; groupChecks.forEach(item => item.disabled = false); groupButtons.forEach(button => { button.disabled = false; }); groupControls(); }
      }
      for (const [id, operation] of Object.entries({
        defaults:'initialize-categories',create:'create',rename:'rename',delete:'delete',
        assign:'bulk-add',unassign:'bulk-remove',replace:'bulk-replace','create-assign':'create-assign'
      })) document.getElementById('group-' + id).addEventListener('click', () => groupChange(operation));
      document.addEventListener("axiom-source-filters-changed", groupControls);
      selectionMode();
      async function bulkLifecycle(action) {
        if (bulkBusy) return;
        const ids = selectedIds();
        if (!ids.length || (action !== 'remove' && !bulkPublicationEligible(action, ids))) return;
        const verb = action === 'remove' ? 'Remove' : action === 'publish' ? 'Publish' : 'Unpublish';
        const rightsIds = new Set(action === 'publish' ? ids.filter(id => groupChecks.find(item => item.value === id).closest('.source-row').querySelector('[data-field="publication-toggle"]').dataset.acknowledgeRights === 'true') : []);
        const rightsTitles = groupChecks.filter(item => rightsIds.has(item.value)).map(item => item.closest('.source-row').querySelector('.source-card').dataset.filterTitle || item.value);
        const suffix = action === 'remove' ? ' Catalog entries will be removed and unpublished; installed files will not be deleted.' : action === 'publish' ? (rightsIds.size ? '\n\nConfirm you have permission to make these documents available to library users:\n' + rightsTitles.join('\n') : '') : ' Installed files will be retained.';
        if (!window.confirm(verb + ' ' + ids.length + ' selected sources?' + suffix)) return;
        bulkBusy = true;
        selectAll.disabled = true;
        selectMode.disabled = true;
        groupChecks.forEach(item => item.disabled = true);
        groupButtons.forEach(button => button.disabled = true);
        let currentRevision = revision;
        const results = [];
        try {
          for (const source_id of ids) {
            const card = groupChecks.find(item => item.value === source_id).closest('.source-row').querySelector('.source-card');
            const title = card.dataset.filterTitle || source_id;
            try {
              const removing = action === 'remove';
              const payload = removing ? {operation:'remove', source_id, fields:{}, revision:currentRevision}
                : {source_id, enabled:action === 'publish', revision:currentRevision};
              if (rightsIds.has(source_id)) payload.acknowledge_rights = true;
              const response = await axiomFetch(removing ? '/api/sources' : '/api/publication', {
                method:'POST', headers:{...(removing ? {'X-Axiom-Removal-Summary':'1'} : {}),...((typeof window !== 'undefined' && window.axiomCsrfHeaders?.()) || {}),'Content-Type':'application/json'}, body:JSON.stringify(payload)});
              const result = await axiomResponseJson(response);
              if (!response.ok) {
                results.push(title + ': ' + (result.error || 'HTTP ' + response.status));
                if (rightsIds.has(source_id) || (response.status === 409 && /revision changed/i.test(result.error || ''))) {
                  results.push('Stopped: verify catalog and publication state before acting on remaining sources.');
                  break;
                }
                continue;
              }
              if (removing) {
                if (!Number.isInteger(result.revision)) throw new Error('Missing updated catalog revision');
                currentRevision = result.revision;
              } else if (Number.isInteger(result.revision)) {
                currentRevision = result.revision;
              }
              results.push(title + ': success');
            } catch (error) {
              results.push(title + ': outcome uncertain — ' + error.message);
              results.push('Stopped; reload to verify remaining sources.');
              break;
            }
          }
          window.alert(results.join('\n'));
          reloadSources();
        } finally {
          bulkBusy = false;
          selectMode.disabled = false;
          groupChecks.forEach(item => item.disabled = false);
          groupButtons.forEach(button => button.disabled = false);
          groupControls();
        }
      }
      for (const action of ['publish','unpublish','remove'])
        document.getElementById('bulk-' + action).addEventListener('click', () => bulkLifecycle(action));
      const dialog = document.getElementById('source-dialog');
      const form = document.getElementById('source-form');
      const guide = document.getElementById('source-guide');
      document.getElementById('source-guide-open').addEventListener('click', () => guide.showModal());
      document.getElementById('source-guide-link').addEventListener('click', event => {
        event.preventDefault();
        guide.showModal();
      });
      const input = name => form.elements.namedItem(name);
      const formFeedback = document.getElementById('source-form-feedback');
      const formBusy = document.getElementById('source-form-busy');
      const formBusyText = document.getElementById('source-form-busy-text');
      const cancelSave = document.getElementById('source-cancel');
      let formPosting = false;
      let uncertainSave = null;
      function acquisitionError(response, result, fallback) {
        if ([502, 503, 504].includes(response.status))
          return new Error('Acquisition outcome uncertain (HTTP ' + response.status + '). Reload and check the source before retrying.');
        return new Error(result.error || fallback + ' (HTTP ' + response.status + ')');
      }
      async function acquisitionFetch(url, options) {
        return axiomFetch(url, options);
      }
      const fieldsToEdit = Array.from(form.querySelectorAll('[name]:not([name="source_id"])'));
      const advanced = document.getElementById('source-advanced');
      const format = input('format');
      const idDisplay = document.getElementById('catalog-id-display');
      const editorGroups = {{ groups|tojson }};
      const editorGroupControls = Array.from(form.querySelectorAll('[data-editor-group]'));
      function updateMembershipCounts() {
        let total = 0;
        for (const control of editorGroupControls) {
          const count = control.querySelectorAll('[data-editor-member]:checked').length;
          total += count;
          control.querySelector('[data-membership-count]').textContent = '(' + count + ' selected)';
        }
        document.getElementById('editor-group-count').textContent = '(' + total + ' selected)';
      }
      editorGroupControls.forEach(control => control.addEventListener('change', updateMembershipCounts));
      let manualFormat = false;
      const uploadFile = document.getElementById("source-upload-file");
      let automaticTitle = false;
      input("title").addEventListener("input", () => { automaticTitle = false; });
      uploadFile.addEventListener("change", () => {
        const file = uploadFile.files[0];
        if (!file) return;
        const title = file.name.replace(/\.(pdf|epub)$/i, "").replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim();
        if (!input("title").value.trim() || automaticTitle) {
          input("title").value = title.slice(0, 512) || "Untitled document";
          automaticTitle = true;
        }
        format.value = /\.epub$/i.test(file.name) ? "epub" : "pdf";
        manualFormat = true;
      });
      function detectFormat() {
        if (manualFormat) return;
        try {
          const path = new URL(input('source_url').value).pathname;
          const lower = path.toLowerCase();
          format.value = lower.endsWith('.zim') ? 'zim' : lower.endsWith('.pmtiles') ? 'pmtiles' : lower.endsWith('.pdf') ? 'pdf' : lower.endsWith('.epub') ? 'epub' : lower.endsWith('.json') ? 'json' : lower.endsWith('.csv') ? 'csv' : 'unspecified';
          if (format.value === 'epub' && form.dataset.operation === 'add' && (!input('title').value.trim() || automaticTitle)) {
            input('title').value = path.split('/').pop().replace(/\.epub$/i, '').replace(/[_-]+/g, ' ').trim().slice(0,512) || 'Untitled EPUB';
            automaticTitle = true;
          }
        } catch (_) { format.value = 'unspecified'; }
      }
      input('source_url').addEventListener('input', detectFormat);
      format.addEventListener('change', () => { manualFormat = true; });
      const endpointTest = document.getElementById('test-update-endpoint');
      const endpointFeedback = document.getElementById('update-endpoint-feedback');
      let editorGeneration = 0;
      let policyTouched = false;
      function discoveryOptions() {
        const structured = ['json','csv'].includes(format.value);
        for (const node of form.querySelectorAll('[data-map-field]')) node.hidden = !['pmtiles', 'zip'].includes(format.value);
        if (format.value === 'csv') input('data_record_path').value = '';
        if (format.value !== 'csv') input('data_index').value = '';
        for (const node of form.querySelectorAll('[data-structured-field]')) {
          node.hidden = !structured || (format.value === 'csv' && !!node.querySelector('[name="data_record_path"]'));
        }
        const method = input('update_method');
        const endpoint = input('update_endpoint');
        for (const option of method.options) {
          option.disabled = (['kiwix', 'archive'].includes(option.value) && format.value !== 'zim') ||
            (option.value === 'kolibri' && format.value !== 'kolibri') ||
            (option.value === 'head' && !['pdf', 'epub'].includes(format.value)) || (option.value === 'builds' && format.value !== 'pmtiles') || (option.value === 'gis' && format.value !== 'zip');
        }
        if (method.selectedOptions[0]?.disabled) method.value = '';
        if (structured) method.value = 'manual';
        const manual = method.value === 'manual';
        const policy = input('update_policy');
        const downloadUrl = input('source_url').value.trim();
        const isDocument = ['pdf','epub'].includes(format.value);
        const supportsDocuments = isDocument &&
          /^https:\/\//.test(downloadUrl) && (!endpoint.value.trim() || endpoint.value.trim() === downloadUrl);
        const supportsGIS = format.value === 'zip' && downloadUrl.startsWith('https://prd-tnm.s3.amazonaws.com/StagedProducts/') && (!endpoint.value.trim() || endpoint.value.trim() === downloadUrl);
        const supportsUnattended = !manual && (['zim', 'pmtiles'].includes(format.value) || supportsDocuments || supportsGIS);
        for (const option of policy.options) {
          if (['automatic', 'scheduled'].includes(option.value)) option.disabled = !supportsUnattended;
          if (option.value === 'recommend') option.disabled = !isDocument;
        }
        if (form.dataset.operation === 'add' && !policyTouched) policy.value = isDocument ? 'recommend' : 'disabled';
        if (policy.selectedOptions[0]?.disabled) policy.value = 'disabled';
        for (const name of ['update_window_start', 'update_window_end']) {
          input(name).required = policy.value === 'scheduled';
        }
        endpoint.disabled = manual;
        if (manual) {
          endpoint.value = '';
          policy.value = 'disabled';
        }
        endpoint.placeholder = method.value === 'kiwix' || (!method.value && format.value === 'zim')
          ? 'https://opds.library.kiwix.org/catalog/v2/entries'
          : (input('source_url').value || 'https://publisher.org/document');
        endpointTest.disabled = manual;
        endpointFeedback.textContent = '';
        editorGeneration++;
      }
      input('update_policy').addEventListener('input', () => { policyTouched = true; });
      input('update_policy').addEventListener('change', () => { policyTouched = true; });
      for (const field of [format, uploadFile, input('source_url'), input('update_method'), input('update_endpoint'), input('update_policy')]) {
        field.addEventListener('input', discoveryOptions);
        field.addEventListener('change', discoveryOptions);
      }
      endpointTest.addEventListener('click', async () => {
        const generation = editorGeneration;
        endpointTest.disabled = true;
        endpointFeedback.textContent = 'Checking endpoint metadata…';
        try {
          const fields = Object.fromEntries(['format','source_url','update_method','update_endpoint']
            .map(name => [name, input(name).value]));
          const response = await axiomFetch('/api/update-endpoint-test', {
            method: 'POST',
            headers: {...(window.axiomCsrfHeaders?.() || {}), 'Content-Type': 'application/json'},
            body: JSON.stringify(fields)
          });
          const result = await axiomResponseJson(response);
          if (!response.ok) throw new Error(result.error || 'Endpoint test failed');
          if (generation === editorGeneration) endpointFeedback.textContent = result.evidence;
        } catch (error) {
          if (generation === editorGeneration) endpointFeedback.textContent = error.message;
        } finally {
          if (generation === editorGeneration) endpointTest.disabled = false;
        }
      });
      const gisResults = document.getElementById('gis-results');
      const gisSearch = document.getElementById('gis-search');
      const gisChoose = document.getElementById('gis-choose');
      const gisFeedback = document.getElementById('gis-feedback');
      let gisProducts = [];
      let gisGeneration = 0;
      function resetGISPicker() {
        gisGeneration++;
        gisProducts = [];
        gisResults.replaceChildren(new Option('Select a product', ''));
        gisResults.disabled = gisChoose.disabled = true;
        gisSearch.disabled = false;
        gisFeedback.textContent = '';
      }
      gisResults.addEventListener('change', () => { gisChoose.disabled = !gisResults.value; });
      gisSearch.addEventListener('click', async () => {
        resetGISPicker();
        const generation = gisGeneration;
        gisSearch.disabled = true;
        gisFeedback.textContent = 'Searching USGS products…';
        const role = document.getElementById('gis-role').value;
        const bbox = document.getElementById('gis-bounds').value.trim();
        try {
          const response = await axiomFetch('/api/map-products?' + new URLSearchParams({role, bbox}));
          const result = await axiomResponseJson(response);
          if (!response.ok) throw new Error(result.error || 'Product search failed');
          if (generation !== gisGeneration) return;
          gisProducts = result.products;
          for (const [index, product] of gisProducts.entries()) {
            gisResults.add(new Option(product.title + ' · ' + product.format + ' · ' + (product.published || 'undated') + ' · ' + Math.ceil(product.size / 1048576) + ' MiB estimated', String(index)));
          }
          gisResults.disabled = !gisProducts.length;
          gisFeedback.textContent = gisProducts.length + ' products found. Select a regional archive.';
        } catch (error) {
          if (generation === gisGeneration) gisFeedback.textContent = error.message;
        } finally {
          if (generation === gisGeneration) gisSearch.disabled = false;
        }
      });
      gisChoose.addEventListener('click', () => {
        const product = gisProducts[Number(gisResults.value)];
        if (!gisResults.value || !product || form.dataset.operation !== 'add') return;
        manualFormat = true;
        format.value = 'zip';
        input('title').value = (product.title + ' — ' + product.role).slice(0, 512);
        input('source_url').value = product.url;
        input('publisher').value = 'US Geological Survey';
        input('edition').value = product.published || product.updated || '';
        input('license').value = 'USGS public domain; retain contributor attribution. Coverage does not establish public access or safety.';
        input('provenance').value = ('USGS TNM product ' + product.id + '; published ' + product.published + '; updated ' + product.updated + '; ' + product.url).slice(0,512);
        input('map_overlay').value = product.role;
        input('map_overlay_layer').value = product.role;
        input('map_input_layer').value = 'Trans_TrailSegment';
        for (const name of ['expected_size_bytes', 'sha256', 'publisher_md5', 'publisher_sha1', 'map_etag']) input(name).value = '';
        input('update_method').value = 'gis';
        input('update_endpoint').value = '';
        policyTouched = true;
        input('update_policy').value = 'notify';
        discoveryOptions();
        gisFeedback.textContent = 'Regional product selected. Save the source to acquire and convert it.';
        showIcon(iconValue);
      });
      function generateId() {
        const base = input('title').value.normalize('NFKD').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 50).replace(/-$/,'') || 'source';
        const used = new Set(Array.from(document.querySelectorAll('.source-card'), card => card.dataset.sourceId));
        let id = base;
        for (let n = 2; used.has(id); n++) id = base + '-' + n;
        return id;
      }
      const iconFile = document.getElementById('source-icon-file');
      const iconPreview = document.getElementById('source-icon-preview');
      const iconRemove = document.getElementById('source-icon-remove');
      let iconValue = null;
      let iconDecode = null;
      function showIcon(value) {
        const title = input('title').value.trim();
        iconPreview.textContent = title.split(/\s+/).slice(0, 2).map(word => Array.from(word)[0]).join('').toUpperCase() || '·';
        iconRemove.disabled = !value;
        if (value) {
          const image = document.createElement('img');
          image.alt = '';
          image.src = 'data:image/png;base64,' + value;
          iconPreview.replaceChildren(image);
        }
      }
      {% include 'artwork-upload.js.j2' %}
      iconFile.addEventListener('change', () => {
        const file = iconFile.files[0];
        if (!file) return;
        const pending = encodeArtwork(file);
        iconDecode = pending;
        pending.then(value => {
          if (iconDecode !== pending) return;
          iconValue = value;
          formFeedback.textContent = '';
          showIcon(value);
        }, error => {
          if (iconDecode !== pending) return;
          iconFile.value = '';
          formFeedback.textContent = error.message || 'Could not read the icon.';
        }).finally(() => {
          if (iconDecode === pending) iconDecode = null;
        });
      });
      iconRemove.addEventListener('click', () => {
        iconDecode = null;
        iconFile.value = '';
        iconValue = '';
        showIcon('');
      });
      input('title').addEventListener('input', () => showIcon(iconValue));
      function openForm(operation, card = null) {
        if (uncertainSave) {
          if (!dialog.open) dialog.showModal();
          return;
        }
        form.reset();
        resetGISPicker();
        document.getElementById("gis-picker").hidden = !!card;
        iconDecode = null;
        iconValue = card?.dataset.catalogIconPng || '';
        automaticTitle = false;
        document.getElementById('source-upload-row').hidden = !!card;
        uploadFile.disabled = !!card;
        formFeedback.textContent = '';
        advanced.open = false;
        format.querySelectorAll('[data-legacy-format]').forEach(option => option.remove());
        manualFormat = !!card;
        idDisplay.hidden = !card;
        idDisplay.textContent = card ? 'Stable ID: ' + card.dataset.sourceId : '';
        document.getElementById('source-dialog-title').textContent = card ? 'Edit source profile' : 'Add source profile';
        form.dataset.operation = operation;
        document.getElementById('source-editor-groups').hidden = !card;
        document.getElementById('source-editor-groups').open = false;
        for (const control of editorGroupControls) {
          control.open = false;
          for (const option of control.querySelectorAll('[data-editor-member]')) {
            option.checked = !!card && editorGroups.some(g => g.kind === control.dataset.editorGroup &&
              g.group_id === option.value && g.source_ids.includes(card.dataset.sourceId));
          }
        }
        updateMembershipCounts();
        if (card) {
          input('source_id').value = card.dataset.sourceId;
          for (const field of fieldsToEdit) {
            const value = card.getAttribute('data-catalog-' + field.name.replaceAll('_', '-')) || '';
            if (field === format && value && !Array.from(format.options).some(option => option.value === value)) {
              const option = new Option(value + ' (existing format)', value);
              option.dataset.legacyFormat = 'true';
              format.add(option);
            }
            field.value = value;
          }
        }
        policyTouched = !!card;
        if (!card) input('update_policy').value = 'disabled';
        else if (!input('update_policy').value) input('update_policy').value = input('update_method').value ? 'disabled' : 'notify';
        discoveryOptions();
        editorBase = card ? {
          sid:card.dataset.sourceId,
          source:sourceAt(rendered, card.dataset.sourceId),
          fields:Object.fromEntries(fieldsToEdit.map(field => [field.name, field.value])),
          icon:iconValue,
          groups:groupShape(rendered),
          membership:Array.from(form.querySelectorAll('[data-editor-member]'), option => option.checked)
        } : null;
        showIcon(iconValue);
        dialog.showModal();
        input('title').focus();
      }
      document.querySelectorAll('[data-review-zim-update]').forEach(button => {
        button.addEventListener('click', async () => {
          if (button.hidden || button.disabled) return;
          const card = button.closest('.source-card');
          const candidateBytes = Number(button.dataset.updateBytes);
          if (!Number.isSafeInteger(candidateBytes) || candidateBytes <= 0) return;
          const feedback = card.querySelector('[data-replacement-feedback]');
          button.disabled = true;
          try {
            const digest = button.dataset.updateSha256;
            card.dataset.reviewPosting = 'true';
            await sourceMutation('/api/action', card, {action:'zim-replacement-update', candidate_sha256:digest},
              'Update download failed', current => {
                const update = current.update_check || {};
                if (digest !== (update.candidate_sha256 || update.candidate_sha1 || update.candidate_md5 || update.candidate_token))
                  throw new Error('Publisher update changed; review the new candidate.');
                return {};
              });
            feedback.textContent = 'Update download accepted.';
            window.axiomRefreshSources?.();
          } catch (error) {
            feedback.textContent = error.message;
          } finally {
            delete card.dataset.reviewPosting;
            button.disabled = false;
            window.axiomRefreshSources?.();
          }
        });
      });
      async function updateEditorGroups(source_id, currentRevision) {
        for (const control of editorGroupControls) {
          const kind = control.dataset.editorGroup;
          for (const option of control.querySelectorAll('[data-editor-member]')) {
            const group = editorGroups.find(g => g.kind === kind && g.group_id === option.value);
            const wasMember = group.source_ids.includes(source_id);
            if (wasMember === option.checked) continue;
            const result = await groupPost({operation:option.checked ? 'add-members' : 'remove-members',
              kind, group_id:option.value, source_ids:[source_id]}, currentRevision);
            currentRevision = result.revision;
          }
        }
        const name = document.getElementById('editor-new-tag').value.trim();
        if (name) {
          const existing = editorGroups.find(g => g.kind === 'tags' && g.name.toLowerCase() === name.toLowerCase());
          let group_id = existing?.group_id;
          if (!group_id) {
            const base = name.normalize('NFKD').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'').slice(0,50).replace(/-$/,'') || 'tag';
            const used = new Set(editorGroups.filter(g => g.kind === 'tags').map(g => g.group_id));
            group_id = base;
            for (let n=2; used.has(group_id); n++) group_id = base + '-' + n;
            const created = await groupPost({operation:'create',kind:'tags',group_id,name}, currentRevision);
            currentRevision = created.revision;
          }
          await groupPost({operation:'add-members',kind:'tags',group_id,source_ids:[source_id]}, currentRevision);
        }
      }
      async function change(operation, source_id, fields, editGroups = false) {
        if (revision === null) throw new Error('Catalog revision unavailable');
        if (operation === 'edit' && editorBase?.sid === source_id) {
          const base = editorBase;
          const changed = Object.fromEntries(Object.entries(fields).filter(([key, value]) =>
            value !== (key === 'icon_png' ? base.icon : base.fields[key])));
          const groupsChanged = !!document.getElementById('editor-new-tag').value.trim() ||
            !same(base.membership, Array.from(form.querySelectorAll('[data-editor-member]'), option => option.checked));
          const structural = ['format','source_url','update_method','update_endpoint','icon_png'].some(key => key in changed);
          await serializeMutation(async () => {
            let result;
            for (let attempt = 0; attempt < 3; attempt++) {
              const data = await freshSnapshot(source_id);
              const current = sourceAt(data, source_id);
              if (!current || !base.source) throw new Error('Source removed or unavailable; unsaved changes retained.');
              const value = (source, key) => source.profile?.[key] ?? source.configuration?.[key] ?? '';
              const conflicts = Object.keys(changed).filter(key =>
                !same(key === 'icon_png' ? base.icon : value(base.source,key), value(current,key)) && !same(changed[key], value(current,key)));
              if (conflicts.length) throw new Error('Source changed in: ' + conflicts.join(', ') + '. Review before saving; your edits are retained.');
              if (groupsChanged && !same(base.groups,groupShape(data)))
                throw new Error('Group memberships changed; review before saving.');
              if (!Object.keys(changed).length) { result = data; break; }
              const response = await acquisitionFetch('/api/sources', {method:'POST',
                headers:{...(window.axiomCsrfHeaders?.() || {}),'Content-Type':'application/json'},
                body:JSON.stringify({operation, source_id, fields:changed, revision:data.revision})});
              result = await axiomResponseJson(response);
              if (revisionConflict(response,result) && attempt < 2) continue;
              if (!response.ok) throw acquisitionError(response,result,'Catalog update failed');
              if (!Number.isInteger(result.revision)) throw axiomApiError('Source save was not confirmed.', true, response.status);
              mutationEpoch++;
              window.axiomSetSourceRevision(result.revision);
              break;
            }
            if (groupsChanged) {
              try { await updateEditorGroups(source_id, result.revision); }
              catch (error) {
                window.alert('Source profile saved, but grouping changes may be incomplete. Reload and review memberships: ' + error.message);
              }
            }
            if (groupsChanged || structural) { reloadSources(); return; }
            dialog.close();
            window.axiomRefreshSources?.();
          });
          return;
        }
        const response = await axiomFetch('/api/sources', {method:'POST', headers:{...(operation === 'remove' ? {'X-Axiom-Removal-Summary':'1'} : {}),...((typeof window !== 'undefined' && window.axiomCsrfHeaders?.()) || {}),'Content-Type':'application/json'},
          body:JSON.stringify({operation, source_id, fields, revision})});
        const result = await axiomResponseJson(response);
        if (!response.ok) throw new Error(result.error || 'Catalog update failed');
        if (!Number.isInteger(result.revision)) throw axiomApiError('Source save was not confirmed.', true, response.status);
        if (editGroups) {
          try {
            if (!Number.isInteger(result.revision)) throw new Error('Missing updated revision');
            await updateEditorGroups(source_id, result.revision);
          } catch (error) {
            window.alert('Source profile saved, but grouping changes may be incomplete. Reload and review memberships: ' + error.message);
          }
        }
        reloadSources();
      }
      async function reconcileSourceSave(pending) {
        const controller = new AbortController();
        const timer = window.setTimeout(() => controller.abort(), 5000);
        try {
          const response = await axiomFetch('/api/sources', {cache:'no-store', signal:controller.signal});
          const data = await axiomResponseJson(response);
          if (!response.ok || !Number.isInteger(data.revision) || !Array.isArray(data.sources))
            throw new Error('Catalog unavailable');
          const current = sourceAt(data, pending.source_id);
          if (current && Object.entries(pending.fields).every(([key,value]) =>
              same(value, current.profile?.[key] ?? current.configuration?.[key] ?? '')) &&
              (!pending.install || current.installed_verified === true)) {
            if (pending.operation === 'edit')
              window.alert('Source profile saved. Reloading to review any grouping changes separately.');
            reloadSources();
            return;
          }
          formFeedback.textContent = pending.message + (current
            ? ' The source exists but its saved fields or installation could not be confirmed.'
            : ' The source is not yet present in the current catalog.') +
            ' No new save was sent. Reload and review the catalog before attempting another save.';
        } catch (_) {
          formFeedback.textContent = pending.message + ' Unable to check the current catalog. No new save was sent; try checking again or reload and review.';
        }
      }
      document.getElementById('source-add').addEventListener('click', () => openForm('add'));
      cancelSave.addEventListener('click', () => { if (!formPosting) dialog.close(); });
      dialog.addEventListener('cancel', event => { if (formPosting) event.preventDefault(); });
      form.addEventListener('invalid', event => {
        if (advanced.contains(event.target)) advanced.open = true;
      }, true);
      form.addEventListener('submit', async event => {
        event.preventDefault();
        if (formPosting) return;
        if (uncertainSave) {
          formPosting = true;
          const button = form.querySelector('[type="submit"]');
          button.disabled = true;
          try { await reconcileSourceSave(uncertainSave); }
          finally { formPosting = false; button.disabled = false; }
          return;
        }
        if (iconDecode) { formFeedback.textContent = 'Wait for the icon preview before saving.'; return; }
        const source_id = form.dataset.operation === 'add' ? generateId() : input('source_id').value;
        const fields = Object.fromEntries(fieldsToEdit.filter(field =>
          (!field.closest('[data-structured-field]') || ['json','csv'].includes(format.value)) &&
          (!field.closest('[data-map-field]') || ['pmtiles', 'zip'].includes(format.value))).map(field => [field.name, field.value]));
        if (iconValue || form.dataset.operation === 'edit') fields.icon_png = iconValue;
        const save = form.querySelector('[type="submit"]');
        formPosting = true;
        save.disabled = true;
        cancelSave.disabled = true;
        formFeedback.textContent = '';
        const file = uploadFile.files[0];
        const isDownload = form.dataset.operation === 'add' && format.value === 'epub' && fields.source_url;
        formBusyText.textContent = file ? 'Uploading and verifying ' + format.value.toUpperCase() + '…' :
          isDownload ? 'Downloading and verifying EPUB…' : 'Saving source…';
        formBusy.hidden = false;
        form.setAttribute('aria-busy', 'true');
        try {
          if (form.dataset.operation === 'add' && file) {
            if (!file.size || file.size > 16 * 1024 * 1024) throw new Error('Choose a PDF or EPUB up to 16 MiB');
            const metadata = Object.fromEntries(Object.entries(fields).filter(([k]) => ['title','description','author','publisher','edition','language','source_url','license','update_method','update_endpoint','update_policy','icon_png'].includes(k)));
            const headers = {...window.axiomCsrfHeaders(), 'Content-Type':format.value === 'epub' ? 'application/epub+zip' : 'application/pdf', 'X-Document-Format':format.value, 'X-Source-ID':source_id,
              'X-Catalog-Revision':String(revision), 'X-PDF-Add':'1',
              'X-PDF-Metadata':encodeURIComponent(JSON.stringify(metadata))};
            if (automaticTitle) headers['X-PDF-Auto-Title'] = '1';
            const response = await acquisitionFetch('/api/pdf-upload', {method:'POST', headers, body:file});
            const result = await axiomResponseJson(response);
            if (!response.ok) throw acquisitionError(response, result, 'Document upload was not confirmed');
            if (!result.installed_verified) throw axiomApiError('Document upload was not confirmed.', true, response.status);
            reloadSources();
          } else if (form.dataset.operation === 'add' && format.value === 'epub' && fields.source_url) {
            const metadata = Object.fromEntries(Object.entries(fields).filter(([k]) => ['title','description','author','publisher','edition','language','source_url','license','update_method','update_endpoint','update_policy','icon_png'].includes(k)));
            const response = await acquisitionFetch('/api/action', {method:'POST', headers:{...((typeof window !== 'undefined' && window.axiomCsrfHeaders?.()) || {}),'Content-Type':'application/json'},
              body:JSON.stringify({source_id, action:'epub-add-download', revision, fields:metadata, auto_title:automaticTitle})});
            const result = await axiomResponseJson(response);
            if (!response.ok) throw acquisitionError(response, result, 'EPUB download was not confirmed');
            if (!result.installed_verified) throw axiomApiError('EPUB download was not confirmed.', true, response.status);
            reloadSources();
          } else { await change(form.dataset.operation, source_id, fields, form.dataset.operation === 'edit'); }
        }
        catch (error) {
          if (error.uncertain) {
            uncertainSave = {source_id, fields, operation:form.dataset.operation, install:!!file || !!isDownload, message:error.message};
            await reconcileSourceSave(uncertainSave);
          } else formFeedback.textContent = error.message;
          formFeedback.focus();
        }
        finally {
          formPosting = false;
          save.disabled = false;
          cancelSave.disabled = false;
          formBusy.hidden = true;
          form.removeAttribute('aria-busy');
        }
      });
      document.querySelectorAll('[data-catalog-edit]').forEach(button => button.addEventListener('click', () => {
        openForm('edit', button.closest('.source-card'));
      }));
      document.querySelectorAll('[data-catalog-remove]').forEach(button => button.addEventListener('click', async () => {
        const source_id = button.dataset.catalogRemove;
        const card = button.closest('.source-card');
        if (button.disabled || card.dataset.deletePosting === 'true') return;
        if (!window.confirm('Remove this source? It will be unpublished automatically. Installed files will not be deleted.')) return;
        const busy = card.querySelector('[data-deletion-busy]');
        const note = card.querySelector('[data-delete-feedback]');
        card.dataset.deletePosting = 'true';
        button.disabled = true;
        busy.hidden = false;
        note.textContent = '';
        try {
          const response = await axiomFetch('/api/sources', {method:'POST',
            headers:{...window.axiomCsrfHeaders(), 'Content-Type':'application/json','X-Axiom-Async-Deletion':'1'},
            body:JSON.stringify({operation:'remove', source_id, fields:{}, revision})});
          const result = await axiomResponseJson(response);
          if (!response.ok || !result.job_id) throw Error(result.error || 'Deletion acceptance not confirmed; review source status.');
          await followFileDeletion(card, result.job_id);
          reloadSources();
        }
        catch (error) { note.textContent = error.message; feedback.textContent = error.message; }
        finally {
          delete card.dataset.deletePosting;
          busy.hidden = true;
          window.axiomRefreshSources?.();
        }
      }));
      {% if catalog.sources | selectattr('adapter', 'in', ['pdf','epub']) | list %}
      async function acquirePDF(card, file = null, trigger = null) {
        const feedback = card.querySelector('[data-pdf-feedback]');
        const buttons = card.querySelectorAll('[data-pdf-download], [data-pdf-upload]');
        if (card.dataset.acquiring === 'true' || !Array.from(buttons).some(button => !button.disabled && !button.hidden)) return;
        const busy = card.querySelector('[data-pdf-busy]');
        const busyText = card.querySelector('[data-pdf-busy-text]');
        if (file && (!file.size || file.size > 16 * 1024 * 1024)) {
          feedback.textContent = 'Choose a document between 1 byte and 16 MiB.';
          return;
        }
        const hadFocus = document.activeElement === trigger;
        card.dataset.acquiring = 'true';
        buttons.forEach(button => button.disabled = true);
        feedback.textContent = '';
        busy.hidden = false;
        const formatLabel = card.dataset.filterFormat.toUpperCase();
        busyText.textContent = (file ? 'Uploading and verifying ' : 'Downloading and verifying ') + formatLabel + '…';
        const action = sourceAction(card, () => busy.hidden ? feedback.textContent : busyText.textContent);
        try {
          const response = file
            ? await acquisitionFetch('/api/pdf-upload', {method:'POST', headers:{...((typeof window !== 'undefined' && window.axiomCsrfHeaders?.()) || {}),'Content-Type':card.dataset.filterFormat === 'epub' ? 'application/epub+zip' : 'application/pdf',
                'X-Document-Format':card.dataset.filterFormat, 'X-Source-ID':card.dataset.sourceId, 'X-Catalog-Revision':String(revision)}, body:file})
            : await acquisitionFetch('/api/action', {method:'POST', headers:{...((typeof window !== 'undefined' && window.axiomCsrfHeaders?.()) || {}),'Content-Type':'application/json'},
                body:JSON.stringify({source_id:card.dataset.sourceId, action:card.dataset.filterFormat === 'epub' ? 'epub-download' : 'pdf-download', revision})});
          const result = await axiomResponseJson(response);
          if (!response.ok) throw acquisitionError(response, result, 'Document acquisition failed');
          if (!result.installed_verified) throw new Error('Document installation was not confirmed');
          if (file) {
            reloadSources();
            return;
          }
          revision = result.revision;
          feedback.textContent = formatLabel + ' downloaded and verified.';
          finishSourceAction(action);
        } catch (error) {
          feedback.textContent = error.message;
        } finally {
          card.dataset.acquiring = 'false';
          busy.hidden = true;
          buttons.forEach(button => button.disabled = card.dataset.acquisitionBlocked === 'true' || button.hidden);
          restoreActionFocus(card, trigger, hadFocus);
          showFilteredAction();
        }
      }
      document.querySelectorAll('[data-pdf-download]').forEach(button => button.addEventListener('click', () => {
        acquirePDF(button.closest('.source-card'), null, button);
      }));
      document.querySelectorAll('[data-pdf-upload]').forEach(button => button.addEventListener('click', () => {
        button.closest('.source-card').querySelector('[data-pdf-file]').click();
      }));
      document.querySelectorAll('[data-pdf-file]').forEach(input => input.addEventListener('change', () => {
        const file = input.files[0];
        input.value = '';
        if (file) acquirePDF(input.closest('.source-card'), file);
      }));
      {% endif %}
      document.querySelectorAll('[data-zim-download]').forEach(button => button.addEventListener('click', async () => {
        if (button.disabled) return;
        const hadFocus = document.activeElement === button;
        button.disabled = true;
        const card = button.closest('.source-card');
        const localFeedback = card.querySelector('[data-zim-feedback]');
        card.dataset.zimPosting = 'true';
        localFeedback.textContent = 'Starting download…';
        const action = sourceAction(card, () => localFeedback.textContent ||
          card.querySelector('[data-field="metrics"]:not([hidden])')?.textContent ||
          card.querySelector('[data-field="status"]').textContent);
        try {
          const response = await acquisitionFetch('/api/action', {method:'POST', headers:{...((typeof window !== 'undefined' && window.axiomCsrfHeaders?.()) || {}),'Content-Type':'application/json'},
            body:JSON.stringify({source_id:card.dataset.sourceId, action:'zim-download', revision})});
          const result = await axiomResponseJson(response);
          if (!response.ok || !result.accepted) {
            throw new Error(result.error || acquisitionError(response, result, 'ZIM acquisition failed').message);
          }
          localFeedback.textContent = 'Download accepted. Waiting for progress…';
          card.dataset.zimAccepted = 'true';
          finishSourceAction(action);
        } catch(error) {
          localFeedback.textContent = error.message;
        } finally {
          delete card.dataset.zimPosting;
          button.disabled = card.dataset.zimAccepted === 'true' || card.dataset.zimBlocked === 'true';
          restoreActionFocus(card, button, hadFocus);
          showFilteredAction();
        }
      }));
      document.querySelectorAll('[data-document-capability-check]').forEach(button => button.addEventListener('click', async () => {
        if (button.disabled) return;
        const card = button.closest('.source-card');
        const feedback = card.querySelector('[data-field="document-capability"]');
        button.disabled = true;
        card.dataset.capabilityPosting = 'true';
        feedback.textContent = 'Checking capability (may verify installed bytes against the publisher)…';
        try {
          const result = await sourceMutation('/api/document-capability', card, {}, 'Capability check failed');
          feedback.textContent = 'Update capability: ' + result.evidence + (result.recommended_policy ? ' · Recommended: ' + (result.recommended_policy === 'notify' ? 'Notify only' : 'Disabled') : '');
        } catch (error) { feedback.textContent = error.message; }
        finally { delete card.dataset.capabilityPosting; button.disabled = false; window.axiomRefreshSources?.(); }
      }));
      document.querySelectorAll('[data-zim-update-check], [data-document-update-check]').forEach(button => button.addEventListener('click', async () => {
        if (button.disabled) return;
        const card = button.closest('.source-card');
        const feedback = card.querySelector('[data-field="discovery-evidence"]');
        const actionFeedback = card.querySelector('[data-zim-feedback], [data-pdf-feedback]');
        if (actionFeedback) actionFeedback.textContent = '';
        button.disabled = true;
        card.dataset.updateCheckPosting = 'true';
        feedback.textContent = 'Checking…';
        try {
          const response = await axiomFetch('/api/update-check', {
            method: 'POST',
            headers: {...((typeof window !== 'undefined' && window.axiomCsrfHeaders?.()) || {}), 'Content-Type': 'application/json'},
            body: JSON.stringify({source_id: card.dataset.sourceId, revision})
          });
          const result = await axiomResponseJson(response);
          if (!response.ok) throw new Error(result.error || 'Update check failed');
          window.axiomRefreshUpdateStatus?.();
          feedback.textContent = {
            update_available: 'Update available',
            up_to_date: 'Up to date',
            no_newer_edition_listed: 'No newer edition found',
            older_candidate: 'Publisher lists an older edition',
            representation_changed: 'Publisher file changed · newer edition unverified',
            representation_unchanged: 'No change detected'
          }[result.state] || (button.hasAttribute('data-document-update-check')
            ? 'Couldn’t compare with the installed file' : 'Unable to check for updates');
          const details = card.querySelector('[data-field="update-evidence"]');
          if (details) details.textContent = result.evidence || '';
        } catch (error) {
          feedback.textContent = error.message || 'Publisher update check unavailable.';
        } finally {
          delete card.dataset.updateCheckPosting;
          button.disabled = false;
        }
      }));
      async function followFileDeletion(card, jobId) {
        const note = card.querySelector('[data-delete-feedback]');
        while (true) {
          const response = await axiomFetch('/api/acquisition-batch', {cache:'no-store'});
          const result = await axiomResponseJson(response);
          if (!response.ok) throw Error('Deletion status unavailable; reload to review.');
          const job = result.jobs.find(row => row.id === jobId);
          if (!job) throw Error('Deletion status no longer retained; review source.');
          note.textContent = job.detail || (job.state === 'queued' ? 'Deletion queued.' : 'Deleting…');
          if (!['queued','running'].includes(job.state)) {
            if (job.state !== 'completed') throw Error(job.detail || 'Deletion did not complete; review remaining files.');
            note.textContent = job.operation === 'remove-source' ? 'Source removed.' : 'Downloaded files deleted.';
            return;
          }
          await new Promise(resolve => setTimeout(resolve, 1500));
        }
      }
      document.querySelectorAll('[data-delete-downloads]').forEach(button => button.addEventListener('click', async () => {
        if (button.disabled) return;
        const card = button.closest('.source-card');
        if (card.dataset.deletePosting === 'true' || card.dataset.deletionPending === 'true') return;
        const feedback = card.querySelector('[data-delete-feedback]');
        const payload = {source_id: card.dataset.sourceId, action: 'delete-downloaded-files', revision};
        async function request(data) {
          const response = await acquisitionFetch('/api/action', {method: 'POST',
            headers: {...window.axiomCsrfHeaders(), 'Content-Type':'application/json',
              ...(data.confirmation ? {'X-Axiom-Async-Deletion':'1'} : {})},
            body: JSON.stringify(data)});
          const result = await axiomResponseJson(response);
          if (!response.ok) throw acquisitionError(response, result, 'File deletion failed');
          return result;
        }
        card.dataset.deletePosting = 'true';
        button.disabled = true;
        feedback.textContent = '';
        try {
          const plan = await request(payload);
          const files = plan.files.map(file => file.filename + ' (' + previewSize(file.bytes) + ')');
          const message = (plan.published ? 'This source will be unpublished first.\n\n' : '') +
            'Permanently delete these downloaded files? The source profile will be kept.\n\n' + files.join('\n');
          if (!window.confirm(message)) return;
          card.querySelector('[data-deletion-busy]').hidden = false;
          const accepted = await request({...payload, confirmation: plan.confirmation});
          if (!accepted.job_id) throw Error('Deletion acceptance was not confirmed; review source status.');
          feedback.textContent = 'Deletion queued.';
          await followFileDeletion(card, accepted.job_id);
        } catch (error) {
          feedback.textContent = error.message;
        } finally {
          delete card.dataset.deletePosting;
          card.querySelector('[data-deletion-busy]').hidden = true;
          window.axiomRefreshSources?.();
        }
      }));
      document.querySelectorAll('[data-delete-staged-update]').forEach(button => button.addEventListener('click', async () => {
        if (button.disabled || !button.dataset.digest) return;
        const card = button.closest('.source-card');
        const edition = button.dataset.edition;
        if (!window.confirm('Delete the staged update files' + (edition ? ' for ' + edition : '') +
            '? The installed edition will stay in service.')) return;
        const feedback = card.querySelector('[data-delete-feedback]');
        card.dataset.stagedDeletePosting = 'true';
        button.disabled = true;
        try {
          await sourceMutation('/api/action', card, {action:'zim-replacement-delete-verified',
            candidate_sha256:button.dataset.digest, confirm:true}, 'Staged update deletion failed');
          feedback.textContent = 'Staged update files deleted.';
        } catch (error) {
          feedback.textContent = error.message;
        } finally {
          delete card.dataset.stagedDeletePosting;
          window.axiomRefreshSources?.();
        }
      }));

      document.querySelectorAll('[data-zim-replacement]').forEach(button => button.addEventListener('click', async () => {
        if (button.disabled) return;
        const card = button.closest('.source-card');
        const operation = button.dataset.zimReplacement;
        if (operation === 'restart' && !window.confirm('Restart update from zero? Retained replacement bytes will be overwritten once the new transfer starts. The installed edition will be kept.')) return;
        if (['activate','rollback'].includes(operation) &&
            !window.confirm(operation === 'activate' ? 'Switch to the verified update? The source will keep its current publication setting.' : 'Restore the previous verified content?')) return;
        const feedback = card.querySelector('[data-replacement-feedback]');
        card.dataset.zimReplacementPosting = 'true';
        card.querySelectorAll('[data-zim-replacement]').forEach(b => b.disabled = true);
        try {
          await sourceMutation('/api/action', card, {action:'zim-replacement-' + operation,
            ...(['activate','rollback','restart'].includes(operation) ? {confirm_restart:true} : {})}, 'Replacement operation failed', current => {
              if (['activate','rollback'].includes(operation) && current.replacement?.review_token)
                return {expected_replacement:current.replacement.review_token};
              return {};
            });
          feedback.textContent = operation === 'activate' ? 'Update publication accepted.' : operation === 'rollback' ? 'Rollback accepted.' : 'Replacement ' + operation + ' accepted.';
        } catch(error) {
          feedback.textContent = error.message;
        } finally {
          delete card.dataset.zimReplacementPosting;
          window.axiomRefreshSources?.();
        }
      }));
      document.querySelectorAll('[data-zim-control]').forEach(button => button.addEventListener('click', async () => {
        if (button.disabled) return;
        const card = button.closest('.source-card');
        const operation = button.dataset.zimControl;
        if (operation === 'cancel' && !window.confirm('Cancel and permanently discard the partial download? Installed versions will be kept.')) return;
        if (operation === 'cancel-keep' && !window.confirm('Cancel this download but retain partial bytes for a possible resume?')) return;
        if (operation === 'restart' && !window.confirm('Restart this download from the beginning? Any retained partial must first be discarded explicitly.')) return;
        if (operation === 'revalidate' && !window.confirm('Recheck the complete retained ZIM using only saved local bytes? No network download will occur.')) return;
        const feedback = card.querySelector('[data-zim-feedback]');
        card.dataset.zimPosting = 'true';
        card.querySelectorAll('[data-zim-control],[data-zim-download]').forEach(b => b.disabled = true);
        try {
          const response = await acquisitionFetch('/api/action', {method:'POST', headers:{...((typeof window !== 'undefined' && window.axiomCsrfHeaders?.()) || {}),'Content-Type':'application/json'},
            body:JSON.stringify({source_id:card.dataset.sourceId, action:'zim-' + operation, revision,
              ...(operation === 'restart' ? {confirm_restart:true} : {})})});
          const result = await axiomResponseJson(response);
          if (!response.ok || !result.accepted) throw acquisitionError(response, result, 'ZIM control failed');
          feedback.textContent = operation === 'pause' ? 'Pausing download…' :
            operation === 'cancel' ? 'Cancelling and discarding partial…' :
            operation === 'cancel-keep' ? 'Cancelling and retaining partial…' :
            operation === 'restart' ? 'Restart requested…' :
            operation === 'retry' ? 'Retry requested…' :
            operation === 'revalidate' ? 'Rechecking retained file offline…' : 'Resuming from saved bytes…';
          card.dataset.zimAccepted = 'true';
        } catch(error) {
          feedback.textContent = error.message;
          delete card.dataset.zimAccepted;
        } finally {
          delete card.dataset.zimPosting;
        }
      }));
      document.querySelectorAll('[data-field="publication-toggle"]').forEach(button => button.addEventListener('click', async () => {
        if (button.disabled) return;
        const enabled = button.dataset.enabled !== 'true';
        const acknowledge = enabled && button.dataset.acknowledgeRights === 'true';
        if (acknowledge && !window.confirm("Publish this PDF to library users? Confirm that you have permission to make it available in this library.")) return;
        const card = button.closest('.source-card');
        const status = card.querySelector('[data-publication-feedback]');
        const hadFocus = document.activeElement === button;
        button.dataset.posting = 'true';
        button.disabled = true;
        status.textContent = enabled ? 'Publishing…' : 'Unpublishing…';
        const action = sourceAction(card, () => status.textContent);
        try {
          const payload = {enabled};
          if (acknowledge) payload.acknowledge_rights = true;
          await sourceMutation('/api/publication', card, payload, 'Publication failed');
          button.dataset.enabled = String(enabled);
          button.textContent = enabled ? 'Unpublish' : 'Publish';
          status.textContent = enabled ? 'Publication enabled.' : 'Source unpublished.';
          finishSourceAction(action);
        } catch (error) {
          status.textContent = error.message;
        } finally {
          delete button.dataset.posting;
          button.disabled = false;
          restoreActionFocus(card, button, hadFocus);
          showFilteredAction();
        }
      }));
    })();
  </script>

  <script id="source-filter-script">
    (() => {
      const fields = ['search','publication','download','format','categories','collections','tags'];
      const nodes = Object.fromEntries(fields.map(key => [key, document.getElementById('source-filter-' + key)]));
      const root = document.getElementById('source-cards');
      const cards = Array.from(root.querySelectorAll('.source-card'));
      const groups = {{ ((catalog|default({})).groups|default([]))|tojson }};
      const values = () => Object.fromEntries(fields.map(key => [key,nodes[key].value]));
      const mobile = matchMedia('(max-width: 640px)');
      const filterSheet = document.getElementById('mobile-filters-sheet');
      const filterApply = document.getElementById('mobile-filters-apply');
      let applied;
      const effectiveValues = () => applied ? {...applied, search: nodes.search.value} : values();
      const defaults = {};
      let layout = {{ ((catalog|default({})).library_layout|default({}))|tojson }};
      let order = {{ ((catalog|default({})).library_order|default([]))|tojson }};
      let saving = false;
      let drag = null;
      const rowOf = card => card.closest('.source-row');
      const published = card => card.dataset.filterPublication === 'published';
      const visibleCards = () => cards.filter(card => !card.hidden);
      const filterToggle = document.getElementById('source-filter-toggle');
      const filterPanel = document.getElementById('source-filters-panel');
      filterToggle.addEventListener('click', () => {
        if (mobile.matches) {
          applied = values();
          filterPanel.hidden = false;
          updatePreview();
          filterSheet.showModal();
          filterToggle.setAttribute('aria-expanded', 'true');
          return;
        }
        filterPanel.hidden = !filterPanel.hidden;
        filterToggle.setAttribute('aria-expanded', String(!filterPanel.hidden));
      });
      function rank(card) {
        return card.dataset.filterPublication === 'published' ? 0 : card.dataset.filterDownload === 'downloaded' ? 1 : 2;
      }
      function matchesFilters(card, v, query) {
        const data = card.dataset;
        return (!query || data.filterTitle.toLocaleLowerCase().includes(query)) &&
            (!v.publication || data.filterPublication === v.publication) &&
            (!v.download || data.filterDownload === v.download) &&
            (!v.format || data.filterFormat === v.format) &&
            ['categories','collections','tags'].every(kind => !v[kind] ||
              groups.some(g => g.kind === kind && g.group_id === v[kind] && g.source_ids.includes(data.sourceId)));
      }
      function updatePreview() {
        const draft = values();
        const count = cards.filter(card => matchesFilters(card, draft, draft.search.trim().toLocaleLowerCase())).length;
        filterApply.textContent = 'Show ' + count + (count === 1 ? ' source' : ' sources');
      }
      function apply(reorder = false) {
        const v = effectiveValues(), query = v.search.trim().toLocaleLowerCase();
        let visible = 0;
        for (const card of cards) {
          const matches = matchesFilters(card, v, query);
          card.hidden = !matches;
          card.closest('.source-row').hidden = !matches;
          if (matches) visible++;
        }
        if (reorder) {
          const positions = new Map(order.map((id, index) => [id, index]));
          cards.sort((a,b) =>
            (positions.get(a.dataset.sourceId) ?? order.length) -
              (positions.get(b.dataset.sourceId) ?? order.length) ||
            rank(a)-rank(b) ||
            a.dataset.filterTitle.localeCompare(b.dataset.filterTitle, undefined, {sensitivity:'base'}) ||
            a.dataset.sourceId.localeCompare(b.dataset.sourceId));
          let next = root.querySelector('.source-row');
          for (const card of cards) {
            const row = card.closest('.source-row');
            if (row === next) next = row.nextElementSibling;
            else root.insertBefore(row, next);
          }
        }
        const movable = visibleCards();
        let divider = movable.some(published) &&
          movable.every((card, index) => published(card) || !movable.slice(index+1).some(published));
        for (const card of cards) {
          const row = rowOf(card);
          const index = movable.indexOf(card);
          row.querySelector('.source-order-controls').hidden = index < 0;
          row.querySelector('[data-order-move="-1"]').disabled = saving || index <= 0;
          row.querySelector('[data-order-move="1"]').disabled = saving || index >= movable.length - 1;
          const separates = divider && !card.hidden && !published(card);
          row.classList.toggle('publication-divider', separates);
          if (separates) divider = false;
        }
        const count = document.getElementById('source-filter-count');
        count.textContent = visible + ' of ' + cards.length + ' sources';
        const active = fields.filter(key => key !== 'search' && v[key] !== (defaults[key] || '')).length;
        const indicator = document.getElementById('source-filter-active');
        indicator.hidden = !active;
        indicator.textContent = String(active);
        document.getElementById('source-filter-empty').hidden = visible !== 0 || cards.length === 0;
        if (applied) updatePreview();
        document.dispatchEvent(new Event('axiom-source-filters-changed'));
      }
      const storageKey = 'theaxiom-source-filters';
      try {
        const saved = JSON.parse(sessionStorage.getItem(storageKey) || '{}');
        for (const key of fields) if (typeof saved[key] === 'string') {
          nodes[key].value = saved[key];
        }
      } catch (_) { /* Filtering still works without storage. */ }
      function save() {
        try { sessionStorage.setItem(storageKey, JSON.stringify(effectiveValues())); } catch (_) {}
      }
      fields.forEach(key => nodes[key].addEventListener(key === 'search' ? 'input' : 'change', () => {
        if (applied && key !== 'search') { updatePreview(); return; }
        save(); apply();
      }));
      document.getElementById('source-filter-reset').addEventListener('click', () => {
        fields.forEach(key => { if (!applied || key !== 'search') nodes[key].value = defaults[key] || ''; });
        if (applied) { updatePreview(); return; }
        save(); apply(true);
      });
      filterApply.addEventListener('click', () => {
        const top = filterToggle.getBoundingClientRect().bottom;
        const anchor = Array.from(root.children).find(row => !row.hidden && row.getBoundingClientRect().bottom > top);
        const offset = anchor?.getBoundingClientRect().top;
        applied = undefined;
        save();
        apply();
        filterSheet.close();
        if (anchor && !anchor.hidden) window.scrollBy(0, anchor.getBoundingClientRect().top - offset);
      });
      filterSheet.addEventListener('close', () => {
        if (applied) {
          for (const key of fields) if (key !== 'search') nodes[key].value = applied[key];
          applied = undefined;
        }
        filterPanel.hidden = true;
        filterToggle.setAttribute('aria-expanded', 'false');
      });
      async function move(card, target, button) {
        const items = visibleCards();
        if (saving || !items.includes(card) || !items.includes(target) || card === target) return;
        const ids = items.map(item => item.dataset.sourceId);
        const moved = ids.slice();
        moved.splice(items.indexOf(card), 1);
        moved.splice(items.indexOf(target), 0, card.dataset.sourceId);
        const positions = new Map(ids.map((id, index) => [id, index]));
        const next = [...new Set([...order, ...cards.map(item => item.dataset.sourceId)])].map(id =>
          positions.has(id) ? moved[positions.get(id)] : id);
        const feedback = document.getElementById('source-order-feedback');
        saving = true;
        apply();
        try {
          const response = await axiomFetch('/api/library-layout', {
            method: 'POST',
            headers: {...window.axiomCsrfHeaders(), 'Content-Type': 'application/json'},
            body: JSON.stringify({revision: window.axiomSourceRevision(),
              layout: {...layout, group_by: layout.group_by || 'none', source_order: next, preserve_source_order: true}})
          });
          const result = await axiomResponseJson(response);
          if (!response.ok) throw new Error(result.error || 'Could not save source order.');
          window.axiomSetSourceRevision(result.revision);
          layout = result.layout;
          order = result.layout.source_order;
          feedback.textContent = 'Source order saved.';
        } catch (error) {
          feedback.textContent = error.message;
        } finally {
          saving = false;
          apply(true);
          if (button) {
            const row = rowOf(card);
            (button.disabled ? row.querySelector('[data-order-move]:not(:disabled)') : button)?.focus();
          }
        }
      }
      root.addEventListener('click', event => {
        const button = event.target.closest('[data-order-move]');
        if (!button) return;
        const card = button.closest('.source-row').querySelector('.source-card');
        const items = visibleCards();
        move(card, items[items.indexOf(card) + Number(button.dataset.orderMove)], button);
      });
      root.addEventListener('pointerdown', event => {
        const grip = event.target.closest('[data-order-grip]');
        if (saving || !grip || !event.isPrimary || event.button !== 0) return;
        grip.setPointerCapture(event.pointerId);
        drag = {id: event.pointerId, row: grip.closest('.source-row')};
      });
      function dropRow(event) {
        const row = document.elementFromPoint(event.clientX, event.clientY)?.closest('.source-row');
        return row && !row.hidden ? row : null;
      }
      function clearDrag() {
        drag?.target?.classList.remove('order-drop-target');
        drag = null;
      }
      root.addEventListener('pointermove', event => {
        if (drag?.id !== event.pointerId) return;
        drag.target?.classList.remove('order-drop-target');
        drag.target = dropRow(event);
        if (drag.target !== drag.row) drag.target?.classList.add('order-drop-target');
      });
      root.addEventListener('pointerup', event => {
        if (drag?.id !== event.pointerId) return;
        const card = drag.row.querySelector('.source-card');
        const target = dropRow(event)?.querySelector('.source-card');
        clearDrag();
        move(card, target);
      });
      root.addEventListener('lostpointercapture', clearDrag);
      window.axiomSourceFilters = {values: effectiveValues, apply, setOrder(next, nextLayout) { order = next; if (nextLayout !== undefined) layout = nextLayout || {}; }};
      apply(true);
      function openLinkedSource() {
        const target = document.getElementById(location.hash.slice(1));
        if (!target || !cards.includes(target)) return;
        fields.forEach(key => { nodes[key].value = ''; });
        applied = undefined;
        apply();
        target.open = true;
        requestAnimationFrame(() => target.scrollIntoView({block:'start'}));
      }
      window.addEventListener('hashchange', openLinkedSource);
      openLinkedSource();
    })();
  </script>
  <script id="mobile-sources-script">
    (() => {
      const media = matchMedia('(max-width: 640px)');
      const byId = id => document.getElementById(id);
      const menu = byId('mobile-admin-menu');
      const search = byId('source-filter-search');
      const searchToggle = byId('mobile-search-toggle');
      const searchSlot = byId('mobile-source-search');
      const filters = byId('mobile-filters-sheet');
      const actions = byId('mobile-actions-sheet');
      const done = byId('mobile-selection-done');
      const add = byId('source-add');
      const selection = byId('source-select-mode');
      const toolbar = menu.closest('nav');
      new ResizeObserver(() => {
        document.querySelector('.sources-admin').style.setProperty(
          '--sources-toolbar-height', toolbar.getBoundingClientRect().height + 'px');
      }).observe(toolbar);
      const moves = [
        ['source-guide-open', byId('mobile-admin-tools')], ['source-organization', byId('mobile-admin-tools')],
        ['source-select-mode', byId('mobile-admin-tools')], ['source-add', byId('mobile-add-control')],
        ['source-filter-toggle', byId('mobile-filter-control')], ['source-filter-search', searchSlot],
        ['group-count', byId('mobile-selection')], ['select-all-label', byId('mobile-selection')],
        ['selection-file-open', actions, true], ['bulk-selection', actions, true],
        ['group-panel', actions, true], ['source-filters-panel', filters, true],
      ].map(([id, target, mobileOnly = false]) => {
        const node = byId(id);
        const slot = document.createComment(id);
        node.before(slot);
        return {node, target, slot, mobileOnly};
      });
      function setSearch(open) {
        searchSlot.hidden = !open;
        searchToggle.setAttribute('aria-expanded', String(open));
      }
      function layout() {
        if (!media.matches) {
          if (filters.open) filters.close();
          if (actions.open) actions.close();
        }
        for (const {node, target, slot, mobileOnly} of moves) {
          if (!mobileOnly || media.matches) target.append(node);
          else slot.after(node);
        }
        (media.matches ? byId('mobile-source-count') : byId('desktop-source-count'))
          .append(byId('source-filter-count'));
        byId('mobile-selection').append(byId('mobile-actions-open'), done);
        add.textContent = '+';
        add.setAttribute('aria-label', 'Add Source');
        setSearch(!!search.value || !searchSlot.hidden);
        if (media.matches) {
          byId('mobile-actions-open').removeAttribute('aria-expanded');
          filters.append(byId('mobile-filters-apply'));
          setSearch(!!search.value);
          byId('source-filters-panel').hidden = true;
          byId('source-filter-toggle').setAttribute('aria-expanded', 'false');
        } else {
          byId('mobile-actions-open').setAttribute('aria-expanded',
            String(document.body.classList.contains('selection-actions-open')));
        }
      }
      searchToggle.addEventListener('click', () => {
        setSearch(searchSlot.hidden);
        if (!searchSlot.hidden) search.focus();
      });
      done.addEventListener('click', () => {
        selection.click();
        menu.querySelector('summary').focus({preventScroll:true});
      });
      const reorder = byId('mobile-reorder');
      reorder.addEventListener('click', () => {
        const active = document.body.classList.toggle('reordering');
        reorder.textContent = active ? 'Finish reordering' : 'Reorder sources';
        reorder.setAttribute('aria-pressed', String(active));
      });
      byId('mobile-actions-open').addEventListener('click', () => {
        if (media.matches) actions.showModal();
        else {
          const opened = document.body.classList.toggle('selection-actions-open');
          byId('mobile-actions-open').setAttribute('aria-expanded', String(opened));
        }
      });
      media.addEventListener('change', layout);
      layout();
    })();
  </script>
  <script id="acquisition-monitor-script">
    (() => {
      const cards = Array.from(document.querySelectorAll('.source-card[data-source-id]'));
      if (!cards.length) return;
      const editableFields = {{ editable_fields|list|tojson }};
      const artifactLabels = {filename: 'Artifact filename', bytes: 'Artifact size (bytes)', sha256: 'Artifact SHA-256'};
      const refreshFeedback = document.getElementById('source-refresh-feedback');
      const updateSummary = document.getElementById('source-update-summary');
      const showUpdateSummary = text => {
        if (!updateSummary) return;
        if (updateSummary.textContent !== text) updateSummary.textContent = text;
        updateSummary.hidden = !text;
      };
      const labels = {queued: 'Queued', downloading: 'Downloading', verifying: 'Verifying checksum',
        publishing: 'Promoting / verifying final file', completed: 'Acquisition completed',
        retrying: 'Waiting to retry', failed: 'Failed', interrupted: 'Interrupted',
        paused: 'Paused', pausing: 'Pausing', cancelling: 'Cancelling', cancelled: 'Cancelled',
        not_started: 'Not downloaded', unavailable: 'Service not installed', unknown: 'Status unknown'};

      {{ transfer_helpers() }}
      function render(card, job, stale, installedSource = null) {
        const field = name => card.querySelector('[data-field="' + name + '"]');
        const put = (name, value) => {
          const node = field(name);
          if (!node) return;
          node.textContent = value;
          node.hidden = !value;
        };
        const verified = !stale && job?.state === 'completed' && job.verified === true && job.active === false;
        const installedBytes = installedSource?.artifact?.bytes;
        const status = installedSource ?
          (Number.isSafeInteger(installedBytes) && installedBytes > 0 ? size(installedBytes) : 'Installed · size unavailable') :
          stale ? 'Stale sample — status unknown' :
          !job ? 'Waiting for status' : (transferStatus(job)?.label || indexStatus(job) || labels[job.state] || 'Status unknown') +
            (job.automatic_retry_count ? ' · automatic retries: ' + job.automatic_retry_count + ' of 3' : '');
        put('status', status);
        field('status').className = 'badge' + (installedSource || verified ?
          ' enabled' : !stale && job?.state === 'failed' ? ' disabled' : '');
        const progress = field('transfer');
        const transfer = job?.active === true && !stale ? transferStatus(job) : null;
        const valid = transfer?.transferPercent != null;
        progress.hidden = !valid;
        progress.value = valid ? transfer.transferPercent : 0;
        const compact = field('summary-progress');
        compact.hidden = !transfer;
        if (transfer?.percent != null) compact.value = transfer.percent;
        else compact.removeAttribute('value');
        put('metrics', transfer ? 'Download: ' + transfer.progress : '');
        const checking = !stale && (job?.state === 'verifying' || job?.state === 'publishing');
        const verify = field('verification');
        verify.hidden = !checking;
        const sample = checking && checksumSample(job);
        if (sample) {
          verify.max = 100;
          verify.value = sample.percent;
        } else {
          verify.removeAttribute('value');
        }
        put('verification-label', checking ? (transfer?.label && job?.conversion_stage ? transfer.text : indexStatus(job) || (sample ? checksumLabel(sample) :
          'Checksum / publishing in progress — percentage unavailable.')) : '');
        put('rate', transfer?.rate || '');
        put('detail', verified ? '' : job?.detail || '');
        put('sample', Number.isFinite(job?.sampled_at) ? new Date(job.sampled_at * 1000).toLocaleString() : '—');
      }
      function controls(card, source, acquisitionStale = false) {
        const field = name => card.querySelector('[data-field="' + name + '"]');
        const pub = source?.publication;
        const blocked = source?.mutation_blocked !== false || !!pub?.error || card.dataset.nativeBusy === 'true' || card.dataset.deletePosting === 'true' || card.dataset.deletionPending === 'true';
        card.querySelector('[data-catalog-edit]').disabled = blocked;
        card.querySelector('[data-catalog-remove]').disabled = blocked;
        if (['pdf','epub'].includes(card.dataset.filterFormat)) {
          card.dataset.acquisitionBlocked = String(blocked || !!pub?.enabled);
          for (const button of card.querySelectorAll('[data-pdf-download], [data-pdf-upload]')) {
            button.hidden = !!pub?.enabled;
            button.disabled = blocked || !!pub?.enabled || card.dataset.acquiring === 'true';
            button.textContent = button.hasAttribute('data-pdf-upload') ?
              (source?.installed_verified ? 'Replace ' : 'Upload ') + card.dataset.filterFormat.toUpperCase() :
              source?.installed_verified ? 'Re-download' : 'Download from URL';
          }
        }
        const updateCheckButton = card.querySelector('[data-zim-update-check], [data-document-update-check]');
        if (updateCheckButton) {
          const canCheck = !!source?.installed_verified && source?.discovery?.method !== 'manual';
          updateCheckButton.hidden = !canCheck;
          updateCheckButton.disabled = !canCheck || card.dataset.updateCheckPosting === 'true';
        }
        const zim = card.querySelector('[data-zim-download]');
        if (zim && ['zim', 'pmtiles', 'json', 'csv', 'zip'].includes(card.dataset.filterFormat)) {
          zim.hidden = !!source?.installed_verified;
          card.dataset.zimBlocked = String(blocked || !!source?.installed_verified || !source?.zim_download);
          if (source?.acquisition && card.dataset.zimAccepted === 'true') {
            delete card.dataset.zimAccepted;
            const localFeedback = card.querySelector('[data-zim-feedback]');
            if (localFeedback) localFeedback.textContent = '';
          }
          const state = source?.acquisition?.state || '';
          const hasPartial = Number(source?.acquisition?.downloaded_bytes || 0) > 0;
          const running = ['queued','downloading','retrying','verifying','pausing','cancelling','publishing'].includes(state);
          const recoverable = ['paused','interrupted','failed'].includes(state) && hasPartial;
          const expected = Number(source?.acquisition?.expected_bytes);
          const complete = Number.isSafeInteger(expected) && expected >= (['json','csv'].includes(card.dataset.filterFormat) ? 1 : 96) &&
            Number(source?.acquisition?.downloaded_bytes) === expected;
          const canRevalidate = recoverable && complete && source?.acquisition?.retained === true;
          const canResume = recoverable && !complete;
          const canCancel = (running && state !== 'publishing') || recoverable;
          const canRestart = ['paused','interrupted','failed','cancelled'].includes(state) && !hasPartial;
          const retries = source?.acquisition?.retry_count ?? (source?.acquisition?.attempt_history || []).filter(a => a.operation === 'retry').length;
          const canRetry = state === 'failed' && retries < 3 &&
            (!hasPartial || !!(source?.acquisition?.etag || source?.acquisition?.last_modified || source?.acquisition?.retry_exhausted));
          zim.hidden = !!source?.installed_verified || recoverable || running;
          zim.disabled = card.dataset.zimBlocked === 'true' || card.dataset.zimPosting === 'true' || card.dataset.zimAccepted === 'true';
          for (const control of card.querySelectorAll('[data-zim-control]')) {
            const op = control.dataset.zimControl;
            control.hidden = op === 'pause' ? !['queued','downloading','retrying','verifying'].includes(state) :
              op === 'resume' ? !canResume :
              op === 'revalidate' ? !canRevalidate :
              op === 'restart' ? !canRestart :
              op === 'retry' ? !canRetry :
              op === 'cancel-keep' ? !canCancel : !canCancel;
            control.disabled = card.dataset.zimPosting === 'true' || card.dataset.zimAccepted === 'true' ||
              (op === 'pause' && !['queued','downloading','retrying','verifying'].includes(state));
          }
        }
        const deleteButton = card.querySelector('[data-delete-downloads]');
        const stagedDelete = card.querySelector('[data-delete-staged-update]');
        const canDeleteStaged = ['verified','rolled_back'].includes(source?.replacement?.state) && !!source.replacement.sha256;
        if (stagedDelete) {
          stagedDelete.hidden = !canDeleteStaged;
          stagedDelete.disabled = blocked || card.dataset.stagedDeletePosting === 'true' ||
            card.dataset.zimReplacementPosting === 'true';
          stagedDelete.dataset.digest = canDeleteStaged ? source.replacement.sha256 : '';
          stagedDelete.dataset.edition = source?.profile?.edition || '';
        }
        if (deleteButton) {
          deleteButton.hidden = canDeleteStaged || (['zim', 'pmtiles', 'json', 'csv', 'zip'].includes(card.dataset.filterFormat) && !source?.installed_verified);
          deleteButton.disabled = blocked || (!!source?.replacement && !['pdf','epub'].includes(source?.adapter)) || card.dataset.deletePosting === 'true';
        }
        const replacement = source?.replacement;
        const replacementState = replacement?.state || '';
        const replacementStatus = card.querySelector('[data-zim-replacement-status]');
        const native = source?.adapter === 'kolibri' && card.dataset.nativeStatusOwned === 'true';
        const replacementTransfer = transferStatus(replacement, true);
        const initialTransfer = source?.acquisition?.active === true && !source?.installed_verified &&
          (source?.zim_download || source?.adapter === "kolibri" || !acquisitionStale) ? transferStatus(source.acquisition) : null;
        const summary = field('transfer-summary');
        if (summary && !native) {
          const text = (replacementTransfer || initialTransfer)?.text || '';
          summary.hidden = !text;
          summary.textContent = text;
        }
        if (!native && replacementTransfer) field('summary-progress').hidden = true;
        else if (!native && initialTransfer) {
          const compact = field('summary-progress');
          compact.hidden = false;
          if (initialTransfer.percent != null) compact.value = initialTransfer.percent;
          else compact.removeAttribute('value');
        } else if (['pdf','epub'].includes(source?.adapter)) field('summary-progress').hidden = true;
        if (replacementStatus) {
          const transfer = replacementTransfer;
          for (const name of ['replacement-progress','replacement-summary-progress']) {
            const bar = field(name);
            if (!bar || native) continue;
            bar.hidden = !transfer;
            if (transfer?.percent != null) bar.value = transfer.percent;
            else bar.removeAttribute('value');
          }
          const replacementLabels = {
            prepared: 'Update ready to download', downloading: 'Downloading update', retrying: 'Waiting to retry update',
            verifying: 'Verifying update', cancelling: 'Cancelling update download',
            verified: 'Update verified and ready to publish', activated: 'Update activated',
            rolled_back: 'Previous edition restored. Update files retained.', failed: 'Update download failed',
            cancelled: 'Update download cancelled', interrupted: 'Update download interrupted',
            unavailable: 'Update status unavailable'
          };
          const replacementText = replacementState ?
            (transfer?.text || replacementLabels[replacementState] || 'Update status unavailable') +
            (replacement.automatic_retry_count ? ' · automatic retries: ' + replacement.automatic_retry_count + ' of 3' : '') +
            (replacement.error ? ' · ' + replacement.error : '') : '';
          if (replacementStatus.textContent !== replacementText) replacementStatus.textContent = replacementText;
          for (const button of (card.querySelectorAll?.('[data-zim-replacement]') || [])) {
            const op = button.dataset.zimReplacement;
            button.hidden = op === 'prepare' ? !source?.replacement_available || !!replacement ||
              source?.update_check?.state === 'update_available' :
              op === 'download' ? !['prepared','failed','interrupted','cancelled'].includes(replacementState) :
              op === 'restart' ? replacement?.can_restart !== true :
              op === 'cancel' ? !['downloading','retrying','verifying'].includes(replacementState) :
              op === 'activate' ? !(replacementState === 'verified' || (['pdf','epub'].includes(source?.adapter) && replacementState === 'rolled_back' && !!replacement?.sha256)) :
              op === 'rollback' ? replacementState !== 'activated' :
              !['prepared','failed','cancelled','interrupted'].includes(replacementState) ||
                (['failed','cancelled','interrupted'].includes(replacementState) && replacement?.can_discard !== true);
            // Replacement controls use their own durable state and backend
            // preconditions. A changed catalog URL makes the old acquisition
            // appear unmatched; it must not disable a safe replacement action.
            if (op === 'download') button.textContent = ['failed','interrupted','cancelled'].includes(replacementState) ? 'Retry update download' : 'Download replacement';
            button.disabled = (['pdf','epub'].includes(source?.adapter) && blocked) || card.dataset.zimReplacementPosting === 'true' ||
              card.dataset.stagedDeletePosting === 'true' ||
              (op === 'prepare' && !source?.replacement_available) ||
              (op === 'download' && !['prepared','failed','interrupted','cancelled'].includes(replacementState));
          }
        }
        if (source?.adapter === 'kolibri' && !native) {
          const publicationSummary = field('publication-summary');
          if (publicationSummary) publicationSummary.textContent = pub?.published ? 'Published' : '';
          const publicationStatus = field('publication-status');
          if (publicationStatus) {
            publicationStatus.hidden = !!pub?.published;
            publicationStatus.textContent = source.kolibri?.publication_phase ? 'Publishing' :
              pub?.ready_for_publication ? 'Verified · ready to publish' : 'Unpublished';
          }
        }
        const toggle = field('publication-toggle');
        if (!toggle || toggle.dataset.posting === 'true') return;
        toggle.dataset.enabled = String(!!pub?.enabled);
        toggle.textContent = pub?.enabled ? 'Unpublish' : 'Publish';
        toggle.dataset.acknowledgeRights = String(!!pub?.requires_rights_acknowledgement);
        toggle.disabled = !pub?.enabled && (blocked || !(pub?.serving || pub?.requires_rights_acknowledgement || pub?.ready_for_publication));
        field('publication-browse').hidden = !pub?.published;
        if (pub?.entry_path) field('publication-browse').href = pub.entry_path;
        field('publication-summary').textContent = !pub || pub.error ? 'Publication status unavailable' : pub.published ? 'Published' : pub.enabled ? (pub.publication_reason || 'Reader unavailable') : '';
        field('publication-status').hidden = !!pub?.published;
        field('publication-status').textContent =
          !pub || pub.error ? 'Publication status unavailable' : pub.published ? 'Published · available in library' :
          pub.enabled ? (pub.publication_reason || 'Enabled · reader unavailable') : pub.serving ? 'Unpublished · ready to publish' : pub.ready_for_publication ? 'Verified · ready to publish' : pub.publication_reason ? 'Unpublished · ' + pub.publication_reason : 'Unpublished · reader not ready';
      }
      let sessionExpired = false;
      function redirectExpiredSession() {
        if (sessionExpired) return;
        sessionExpired = true;
        const feedback = document.getElementById('catalog-feedback');
        if (feedback) feedback.textContent = 'Your administrator session expired. Sign in again.';
        // Preserve only a same-origin return path; login itself remains the
        // sole place where credentials are collected.
        window.location.assign('/admin/login');
      }
      let polling = false, pollAgain = false, pollTimer = null, pollFailures = 0;
      async function refresh() {
        if (sessionExpired || document.hidden) return;
        if (polling) { pollAgain = true; return; }
        if (pollTimer !== null) window.clearTimeout(pollTimer);
        polling = true;
        const controller = new AbortController();
        const timer = window.setTimeout(() => controller.abort(), 5000);
        try {
          const epoch = window.axiomSourceEpoch?.();
          const response = await axiomFetch('/api/sources', {cache: 'no-store', signal: controller.signal, headers: {'X-Axiom-Omit-Artwork':'1'}});
          if (response.status === 401) {
            redirectExpiredSession();
            return;
          }
          if (!response.ok) throw new Error('Status unavailable');
          const data = await axiomResponseJson(response);
          pollFailures = 0;
          if (epoch !== window.axiomSourceEpoch?.()) { pollAgain = true; return; }
          if (Number.isInteger(window.axiomSourceRevision()) && data.revision < window.axiomSourceRevision()) { pollAgain = true; return; }
          if (window.axiomAcceptSourceSnapshot && !window.axiomAcceptSourceSnapshot(data)) return;
          showUpdateSummary(data.update_summary || '');
          window.axiomShowUpdateAvailability?.(data.available_updates, data.update_stages);
          const sources = new Map(data.sources.map(source => [source.source_id, source]));
          const focused = document.activeElement;
          const focusedCard = focused.closest('.source-card');
          const anchor = focused.closest('.source-row') || Array.from(document.querySelectorAll('.source-row'))
            .find(row => !row.hidden && row.getBoundingClientRect().bottom > 0 &&
              row.getBoundingClientRect().top < window.innerHeight);
          const anchorTop = anchor?.getBoundingClientRect().top;
          cards.forEach(card => {
            const source = sources.get(card.dataset.sourceId);

            if (source && !source.adapter) {
              card.querySelector('[data-field="status"]').textContent = 'Not yet supported';
            } else if (source?.adapter === 'catalog') {
              const counts = source.catalog_status;
              const badge = card.querySelector('[data-field="status"]');
              badge.textContent = !counts || counts.error ? 'Status unavailable' :
                counts.downloaded ? counts.downloaded+' downloaded · '+counts.published+' published' :
                counts.unavailable ? 'Not installed or invalid' : 'Not downloaded';
              badge.className = 'badge' + (counts?.downloaded ? ' enabled' : '');
            } else if (['pdf','epub'].includes(source?.adapter)) {
              card.querySelector('[data-field="status"]').textContent = source.installed_verified ? size(source.artifact?.bytes) : (source.artifact ? 'Not installed or invalid' : 'Not downloaded');
              card.querySelector('[data-field="status"]').className = 'badge' + (source.installed_verified ? ' enabled' : '');
            } else if (source?.adapter === 'kolibri') {
              // Independent native polling owns transfer feedback once it has
              // a valid snapshot; use the catalog as a bootstrap fallback.
              if (card.dataset.nativeStatusOwned !== 'true') {
                if (source.acquisition || source.installed_verified) render(card, source.acquisition, false, source.installed_verified ? source : null);
                else card.querySelector('[data-field="status"]').textContent = 'Not downloaded';
                document.dispatchEvent(new CustomEvent('axiom-kolibri-status', {detail:{source_id:source.source_id,status:source.kolibri}}));
              }
            } else if (source?.installed_verified) {
              render(card, source.acquisition, false, source);
            } else if (source?.zim_download) {
              if (source.acquisition) render(card, source.acquisition, false);
              else card.querySelector('[data-field="status"]').textContent = 'Not downloaded';
            } else if (source?.artifact) render(card, source.acquisition, data.acquisition_stale !== false);
            else card.querySelector('[data-field="status"]').textContent = data.acquisition_stale ? 'Status unavailable' :
              source?.mutation_blocked !== false ? 'Acquisition unresolved' : 'Not downloaded';
            const history = card.querySelector('[data-field="acquisition-history"]');
            if (history) {
              const acquired = source?.acquisition;
              const timestamp = seconds => new Date(seconds * 1000).toLocaleString();
              const attempts = acquired?.attempt_history || [];
              history.textContent = attempts.slice(-5).reverse().map(attempt =>
                timestamp(attempt.finished_at) + ' · ' +
                (attempt.state === 'completed' ? 'Succeeded' : labels[attempt.state])).join('\n') ||
                'No attempts recorded.';
              const last = acquired?.last_successful_acquisition;
              card.querySelector('[data-field="last-acquisition"]').textContent = last ? timestamp(last) : '—';
            }
            const updateDetails = card.querySelector('[data-field="update-details"]');
            const update = source?.update_check;
            const evidence = card.querySelector('[data-field="discovery-evidence"]');
            if (evidence) {
              const description = {
                update_available: 'Newer edition listed with verification evidence',
                up_to_date: 'Installed edition matches publisher metadata',
                no_newer_edition_listed: 'No newer edition found',
                older_candidate: 'Publisher lists an older edition',
                representation_changed: 'Publisher file changed · newer edition unverified',
                representation_unchanged: 'No change detected',
                unable_to_determine: ['pdf', 'epub'].includes(source?.adapter)
                  ? 'Couldn’t compare with the installed file' : 'Unable to check for updates'
              };
              const hasCheck = update && (update.checked_at || update.stale ||
                update.evidence !== 'no current check evidence');
              if (card.dataset.updateCheckPosting !== 'true') evidence.textContent = hasCheck ? (update.stale ? 'Last update check is stale' :
                update.state === 'update_available' ? '' : description[update.state] || '') :
                (source?.installed_verified && source?.discovery?.method && source.discovery.method !== 'manual' ? 'No update check recorded' : '');
            }
            const capabilityDisplay = card.querySelector('[data-field="document-capability"]');
            if (capabilityDisplay && source && card.dataset.capabilityPosting !== 'true') {
              const cap = source.document_capability;
              capabilityDisplay.textContent = cap ? 'Update capability: ' + cap.evidence +
                (cap.recommended_policy ? ' · Recommended: ' + (cap.recommended_policy === 'notify' ? 'Notify only' : 'Disabled') : '') : '';
            }
            const automatic = card.querySelector('[data-field="automatic-update"]');
            if (automatic) {
              const auto = source?.automatic_update;
              automatic.hidden = !auto?.policy;
              automatic.textContent = auto?.policy ? [
                'Update policy: ' + (source.configuration?.update_policy === 'recommend' ? 'Recommendation pending (checks disabled)' : auto.policy === 'notify' ? 'Notify only' : auto.policy[0].toUpperCase() + auto.policy.slice(1)),
                auto.next, auto.check, auto.attempt ? 'Last automatic attempt: ' + auto.attempt : '',
                auto.server_time ? `Server local: ${auto.server_time} (${auto.time_zone})` : ''
              ].filter(Boolean).join(' · ') : '';
            }
            const technical = card.querySelector('[data-field="update-evidence"]');
            if (technical && card.dataset.updateCheckPosting !== 'true') {
              technical.textContent = update ? [
                update.evidence,
                update.checked_at ? 'Last check ' + new Date(update.checked_at * 1000).toLocaleString() : '',
                update.last_successful_check_at ?
                  'Last successful check ' + new Date(update.last_successful_check_at * 1000).toLocaleString() : '',
                update.last_known_candidate_edition ? 'Last known candidate ' + update.last_known_candidate_edition : '',
                update.candidate_edition ? 'Candidate ' + update.candidate_edition : '',
                update.candidate_sha256 ? 'SHA-256 ' + update.candidate_sha256 : update.candidate_sha1 ? 'SHA-1 ' + update.candidate_sha1 : update.candidate_md5 ? 'MD5 ' + update.candidate_md5 : ''
              ].filter(Boolean).join(' · ') : '';
            }
            const hasUpdate = update?.state === "update_available" || !!update?.candidate_token;
            if (source) card.dataset.updatePolicy = source.automatic_update?.policy || "";
            if (updateDetails) {
              updateDetails.hidden = !hasUpdate;
              const incoming = update?.candidate_bytes;
              const installed = source?.installed_verified === true ? source.artifact?.bytes : null;
              const estimate = Number.isSafeInteger(incoming) && incoming > 0 ?
                ' · Estimated transfer and staging: ' + size(incoming) +
                (update.candidate_token ? ' · Installed and candidate files together: ' : ' · Installed and candidate archives together: ') +
                (Number.isSafeInteger(installed) && installed > 0 && Number.isSafeInteger(installed + incoming) ?
                  size(installed + incoming) : 'unknown') : '';
              updateDetails.textContent = hasUpdate
                ? (card.dataset.updatePolicy === 'disabled' ? 'Saved publisher result (updates disabled) · ' : '') + (update.candidate_token ? 'Publisher file changed; newer edition not independently verified' : 'Installed edition: ' + (update.installed_edition || 'unknown') +
                  ' · Publisher edition: ' + (update.candidate_edition || 'unknown')) +
                  estimate + ' · Candidate: ' + (update.candidate_url || 'unavailable') +
                  ' · The installed edition remains in service until you publish the verified update.'
                : '';
            }
            const review = card.querySelector('[data-review-zim-update]');
            if (review) {
              review.hidden = !hasUpdate || !Number.isSafeInteger(update?.candidate_bytes) || !!source?.mutation_blocked ||
                (!!source?.replacement && source.replacement.state !== 'activated');
              review.disabled = card.dataset.reviewPosting === 'true';
              if (!review.hidden) {
                review.dataset.updateSha256 = update.candidate_sha256 || update.candidate_sha1 || update.candidate_md5 || update.candidate_token || '';
                review.dataset.updateBytes = String(update.candidate_bytes);
              }
            }
            controls(card, source, data.acquisition_stale !== false);
            if (source) {
              const title = card.querySelector('.source-header h3');
              const subtitle = card.querySelector('.source-subtitle');
              if (source.profile?.title !== undefined) {
                card.dataset.filterTitle = source.profile.title;
                if (title) title.textContent = source.profile.title;
              }
              if (subtitle && source.configuration?.format) subtitle.textContent =
                source.configuration.format.toUpperCase() + (source.profile?.description ? ' · ' + source.profile.description : '');
              const policy = card.querySelector('[data-field="discovery-status"]');
              const selected = source.automatic_update?.policy;
              if (policy && selected) policy.textContent = 'Update policy: ' +
                (selected === 'notify' ? 'Notify only' : selected[0].toUpperCase() + selected.slice(1));
              for (const field of editableFields) {
                if (field === 'icon_png') continue;
                const attribute = 'data-catalog-' + field.replaceAll('_', '-');
                card.setAttribute(attribute, source.profile?.[field] ?? source.configuration?.[field] ?? '');
              }
              for (const node of card.querySelectorAll('[data-source-config], [data-source-artifact]')) {
                const value = (node.dataset.sourceConfig ? source.configuration?.[node.dataset.sourceConfig] :
                  source.artifact?.[node.dataset.sourceArtifact]) ?? '';
                node.textContent = value;
                const label = node.previousElementSibling;
                label.hidden = node.hidden = value === '';
                if (node.dataset.sourceArtifact) label.textContent = value === '' ? '' : artifactLabels[node.dataset.sourceArtifact];
              }
              for (const node of card.querySelectorAll('[data-source-profile]')) {
                const name = node.dataset.sourceProfile;
                const installedEdition = name === 'edition' && source.installed_edition;
                node.textContent = installedEdition || source.profile?.[name] || '';
                if (name === 'edition') node.previousElementSibling.textContent = installedEdition ? 'Installed edition:' : 'Edition:';
                node.parentElement.hidden = !node.textContent;
              }
            }
            const publication = source?.publication_filter || 'unknown';
            const download = source?.download_filter || 'unknown';
            card.dataset.filterPublication = publication;
            card.dataset.filterDownload = download;
          });
          window.axiomMarkSourcesRendered?.(data);
          window.axiomSourceFilters?.setOrder(data.library_order || [], data.library_layout);
          window.axiomSourceFilters?.apply(true);
          if (focusedCard && !focusedCard.hidden && document.activeElement === document.body) {
            const control = focused.disabled || focused.hidden ? focusedCard.querySelector('.source-header') : focused;
            control.focus({preventScroll: true});
          }
          if (anchor && !anchor.hidden) {
            const offset = anchor.getBoundingClientRect().top - anchorTop;
            if (offset) window.scrollBy(0, offset);
          }
          refreshFeedback.hidden = true;
        } catch (_) {
          pollFailures = Math.min(pollFailures + 1, 5);
          refreshFeedback.hidden = false;
        } finally {
          window.clearTimeout(timer);
          polling = false;
          if (!sessionExpired && !document.hidden) {
            const delay = pollAgain ? 0 :
              pollFailures ? Math.min(60000, 5000 * (2 ** (pollFailures - 1))) : 2000;
            pollAgain = false;
            pollTimer = window.setTimeout(refresh, delay);
          }
        }
      }
      window.axiomRefreshSources = refresh;
      document.addEventListener('visibilitychange', () => {
        if (document.hidden) {
          if (pollTimer !== null) window.clearTimeout(pollTimer);
          pollTimer = null;
        } else if (!sessionExpired) {
          refresh();
        }
      });
      refresh();
    })();
  </script>

  <script id="update-availability-script">
    (() => {
      let count = {{ catalog.available_updates|default(0)|tojson }};
      function render() {
        document.getElementById('update-availability').textContent = count === 1 ? 'An update is available' :
          count > 1 ? 'Updates are available' : '';
      }
      window.axiomShowUpdateAvailability = value => { count = Number(value) || 0; render(); };
      if (location.hash === '#update-review') location.replace('/admin/updates');
      render();
    })();
  </script>
  {% elif page == "activity" %}
  <script id="source-activity-script">
  (() => {
    const source = document.getElementById('activity-source'), action = document.getElementById('activity-action');
    const list = document.getElementById('activity-list'), status = document.getElementById('activity-status');
    const older = document.getElementById('activity-older');
    const labels = {added:'Source added', removed:'Source removed', edited:'Source edited', published:'Published',
      unpublished:'Unpublished', downloaded:'Downloaded', uploaded:'Uploaded', staged:'Update downloaded and staged', deleted:'Installed content deleted',
      updated:'Update activated', rolled_back:'Rolled back', download_failed:'Download failed', download_cancelled:'Download cancelled', update_discovered:'Update discovered', update_queued:'Update queued',
      update_started:'Update processing started', update_deferred:'Update deferred', update_failed:'Update failed', update_cancelled:'Update cancelled'};
    let cursor = null, request = 0;
    function options(select, values) {
      const selected = select.value;
      select.replaceChildren(new Option(select === source ? 'All sources' : 'All actions', ''));
      for (const [id, name] of values) select.add(new Option(name, id));
      select.value = selected;
    }
    async function load(before) {
      const id = ++request;
      older.disabled = true;
      const params = new URLSearchParams();
      if (source.value) params.set('source', source.value);
      if (action.value) params.set('action', action.value);
      if (before) params.set('before', before);
      try {
        const response = await axiomFetch('/api/source-activity?' + params);
        if (!response.ok) throw Error();
        const data = await axiomResponseJson(response);
        if (id !== request) return;
        options(source, data.sources.map(item => [item.source_id, item.name]));
        options(action, data.actions.map(item => [item, labels[item] || item]));
        list.replaceChildren();
        for (const event of data.events) {
          const row = document.createElement('li'), title = document.createElement('strong');
          title.textContent = event.name + ' — ' + (labels[event.action] || event.action);
          row.append(title);
          const detail = document.createElement('p');
          detail.textContent = new Date(event.timestamp).toLocaleString() + ' · ' + event.trigger +
            ' · ' + event.outcome + (event.old_edition || event.new_edition ? ' · ' +
            (event.old_edition || '—') + ' → ' + (event.new_edition || '—') : '');
          if (event.reason) detail.textContent += ' · ' + event.reason;
          row.append(detail); list.append(row);
        }
        status.textContent = data.events.length ? data.events.length + ' events' : 'No source activity recorded.';
        cursor = data.next; older.disabled = !cursor;
      } catch (_) { if (id === request) status.textContent = 'Source activity unavailable.'; }
    }
    source.addEventListener('change', () => load(null));
    action.addEventListener('change', () => load(null));
    document.getElementById('activity-newest').addEventListener('click', () => load(null));
    older.addEventListener('click', () => load(cursor));
    load(null);
  })();
  </script>
  {% elif page == "updates" %}
  <script id="update-review-script">
    (() => {
      {{ transfer_helpers() }}
      const byId = id => document.getElementById(id);
      const list = byId('update-review-list');
      const all = byId('select-all-updates');
      const download = byId('download-updates');
      const publish = byId('publish-updates');
      const checkAll = byId('check-all-updates');
      const pause = byId('updates-pause');
      const filter = byId('update-filter-state');
      const search = byId('update-filter-search');
      const sweepFeedback = byId('update-sweep-feedback');
      const batchFeedback = byId('update-batch-feedback');
      let choices = [], catalog, jobs = [], revision, rendered, schedule, paused;
      let posting = false, sweepState = 'idle', pendingChecks = false, startingSweep = false;
      let selectOnOpen = true, reviewRequest = 0, refreshing = false, settingsBusy = false, changingPause = false;
      const selectedKeys = new Set();
      const acceptedDownloads = new Set();
      const rejected = new Map();
      const individualChecks = new Set();
      const individualFeedback = new Map();
      const stateLabels = {available:'Update available', active:'Queued / downloading', staged:'Verified / staged',
        applied:'Applied', failed:'Failed / needs attention', unknown:'Update status unknown', current:'Up to date', disabled:'Update policy disabled'};
      const currentStates = ['up_to_date','no_newer_edition_listed','older_candidate','representation_unchanged'];
      const failedStates = ['failed','cancelled','interrupted','paused','rolled_back','unavailable'];
      const activeStates = ['queued','running','downloading','retrying','verifying','publishing','activating','cancelling','pausing'];
      const checking = () => startingSweep || sweepState === 'running' || individualChecks.size > 0;
      const byteSize = bytes => {
        if (!Number.isFinite(bytes)) return 'Unknown';
        const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB'];
        let unit = 0;
        while (bytes >= 1024 && unit < units.length - 1) { bytes /= 1024; unit++; }
        return new Intl.NumberFormat(undefined, {maximumFractionDigits: 1}).format(bytes) + ' ' + units[unit];
      };
      const timeLabel = seconds => Number.isFinite(seconds) && seconds > 0
        ? new Date(seconds * 1000).toLocaleString() : 'Not recorded';
      const policyLabel = policy => ({notify:'Notify only', automatic:'Automatic', scheduled:'Scheduled', disabled:'Disabled'}[policy] || 'Unknown');

      async function request(path, body) {
        const response = await axiomFetch(path, body === undefined ? {cache:'no-store'} : {method:'POST', headers:{
          ...(window.axiomCsrfHeaders?.() || {}), 'Content-Type':'application/json'
        }, body:JSON.stringify(body)});
                if (response.status === 401) window.location.assign('/admin/login');
        const result = await axiomResponseJson(response);
        if (!response.ok) throw new Error(result.error || 'Update status is unavailable');
        return result;
      }
      function actionLabel(operation, count) {
        const verb = operation === 'download-update' ? 'Download' : 'Publish';
        return verb + ' ' + count + (count === 1 ? ' update' : ' updates');
      }
      const eligible = () => choices.filter(item => !item.control.disabled);
      const selected = () => eligible().filter(item => selectedKeys.has(item.key));
      function selectionChanged() {
        const items = eligible(), picked = selected();
        const downloads = picked.filter(item => item.operation === 'download-update');
        const publications = picked.length - downloads.length;
        const bytes = downloads.reduce((sum, item) => sum + item.bytes, 0);
        all.checked = items.length > 0 && picked.length === items.length;
        all.indeterminate = picked.length > 0 && !all.checked;
        all.disabled = posting || checking() || !items.length;
        download.disabled = posting || checking() || !downloads.length;
        publish.disabled = posting || checking() || !publications;
        download.textContent = downloads.length ? actionLabel('download-update', downloads.length) : 'Download updates';
        publish.textContent = publications ? actionLabel('publish-update', publications) : 'Publish verified updates';
        checkAll.disabled = posting || checking();
        checkAll.textContent = startingSweep || sweepState === 'running' ? 'Checking for updates…' : 'Check for all updates';
        for (const button of list.querySelectorAll('[data-check-source]'))
          button.disabled = posting || checking();
        byId('update-selection-size').textContent = picked.length ? picked.length + ' selected' +
          (downloads.length ? ' · Selected download estimate and additional storage required: ' + byteSize(bytes) : '') : '';
      }

      function rowsFromSources() {
        const latest = new Map();
        for (const job of jobs) {
          if (['download-update','publish-update','automatic-update'].includes(job.operation) && !latest.has(job.source_id))
            latest.set(job.source_id, job);
        }
        return catalog.sources.flatMap(source => {
          const sid = source.source_id, replacement = source.replacement || {}, update = source.update_check || {};
          const job = latest.get(sid), auto = source.automatic_update || {}, discovery = source.discovery || {};
          if (!source.installed_verified && !job && !replacement.state) return [];
          const disabled = auto.policy === "disabled";
          const pending = job && activeStates.includes(job.state) || activeStates.includes(replacement.state);
          const verified = source.installed_verified && (replacement.state === 'verified' || (['pdf','epub'].includes(source.adapter) && replacement.state === 'rolled_back' && !!replacement.sha256));
          const available = !disabled && source.installed_verified && !update.stale && (update.state === 'update_available' || !!update.candidate_token) &&
            Number.isFinite(update.candidate_bytes) && update.candidate_bytes > 0 &&
            (!replacement.state || replacement.state === 'activated');
          const operation = pending || source.mutation_blocked ? null : verified ? 'publish-update' : available ? 'download-update' : null;
          const digest = verified ? replacement.sha256 : (update.candidate_sha256 || update.candidate_sha1 || update.candidate_md5 || update.candidate_token);
          let state = 'unknown', label;
          if (pending) {
            state = 'active';
            label = activeStates.includes(replacement.state) ? replacement.state : job.state;
            label = label[0].toUpperCase() + label.slice(1);
            if (job?.operation === 'publish-update') label = 'Publication ' + label.toLowerCase();
          } else if (verified) { state = 'staged'; if (replacement.state === 'rolled_back') label = 'Rolled back · verified update retained'; }
          else if (failedStates.includes(replacement.state)) {
            state = 'failed';
            if (replacement.state === 'rolled_back') label = 'Rolled back';
          } else if (available) { state = 'available'; if (update.candidate_token) label = 'Publisher file changed · ready to download'; }
          else if (job && failedStates.includes(job.state)) state = 'failed';
          else if (disabled && replacement.state === 'prepared') { state = 'unknown'; label = 'Update prepared · review source'; }
          else if (disabled) {
            state = 'disabled';
            label = 'Update policy disabled' + (update.stale ? ' · Last check stale' :
              update.state === 'update_available' || update.candidate_token ? ' · Historical update available' :
              update.state === 'unable_to_determine' ? ' · Last check inconclusive' : '');
          }
          else if (rejected.has(sid)) state = 'failed';
          else if (replacement.state === 'activated' || job?.state === 'completed' && ['publish-update','automatic-update'].includes(job.operation)) state = 'applied';
          else if (update.state === 'representation_changed') label = 'Publisher file changed · newer edition unverified';
          else if (!source.installed_verified) label = 'Installed content unavailable';
          else if (source.mutation_blocked) label = 'Update actions blocked';
          else if (update.stale) label = 'Last update check is stale';
          else if (currentStates.includes(update.state)) {
            state = 'current';
            if (update.state === 'older_candidate') label = 'Publisher lists an older edition';
            if (update.state === 'no_newer_edition_listed') label = 'No newer edition found';
          } else if (discovery.method === 'manual') {
            state = 'current'; label = 'Manual discovery · not checked automatically';
          } else if (replacement.state === 'prepared') label = 'Update prepared · review source';
          return [{sid, title:source.profile.title, operation, digest, state, label:label || stateLabels[state],
            key:sid + ':' + operation + ':' + digest, job, replacement, disabled,
            installed:source.installed_edition || update.installed_edition || 'Unknown',
            edition:verified ? source.configuration.edition || update.candidate_edition : update.candidate_edition,
            bytes:verified ? 0 : update.candidate_bytes,
            stagedBytes:replacement.expected_bytes || replacement.downloaded_bytes || update.candidate_bytes,
            installedBytes:source.artifact?.bytes,
            evidence:update.evidence, checked:update.checked_at,
            lastSuccessful:update.last_successful_check_at,
            problem:rejected.get(sid), blocked:source.mutation_blocked,
            auto, periodic:discovery.periodic, canCheck:source.installed_verified && discovery.method && discovery.method !== 'manual',
            checkFeedback:individualFeedback.get(sid)}];
        });
      }
      function renderReview() {
        if (!catalog) return;
        const rows = rowsFromSources();
        const ready = rows.filter(row => row.state === 'available' || row.state === 'staged').length;
        const active = rows.filter(row => row.state === 'active').length;
        const attention = rows.filter(row => ['failed','unknown'].includes(row.state)).length;
        byId('updates-count').textContent = ready + ' ready for download or publication · ' + active + ' in progress · ' + attention + ' need review';
        const query = search.value.trim().toLocaleLowerCase();
        const shown = rows.filter(row => (!query || row.title.toLocaleLowerCase().includes(query)) &&
          (filter.value === 'all' || (filter.value === 'disabled' ? row.disabled : filter.value === 'attention' ? ['available','active','staged','failed','unknown'].includes(row.state) : row.state === filter.value)));
        // Keep selection tied to operation and digest across refreshes and filters.
        if (selectOnOpen) for (const row of rows) if (row.operation && row.digest) selectedKeys.add(row.key);
        for (const row of rows) if (row.operation === 'publish-update' && row.digest && acceptedDownloads.delete(row.sid)) selectedKeys.add(row.key);
        const validKeys = new Set(rows.filter(row => row.operation && row.digest).map(row => row.key));
        for (const key of selectedKeys) if (!validKeys.has(key)) selectedKeys.delete(key);
        const signature = JSON.stringify([shown, filter.value, query, schedule?.next_run, schedule?.time_zone]);
        if (signature === rendered && !selectOnOpen) { selectionChanged(); return; }
        rendered = signature;
        selectOnOpen = false;
        const focused = document.activeElement?.dataset.updateSource;
        const focusedCheck = document.activeElement?.dataset.checkSource;
        list.replaceChildren();
        choices = [];
        for (const row of shown) {
          const item = document.createElement('li');
          item.dataset.updateState = row.state;
          const heading = document.createElement('div');
          heading.className = 'update-row-heading';
          const title = document.createElement(row.operation && row.digest ? 'label' : 'strong');
          if (row.operation && row.digest) {
            const control = document.createElement('input');
            control.type = 'checkbox';
            control.dataset.updateSource = row.sid;
            control.checked = selectedKeys.has(row.key);
            control.addEventListener('change', () => {
              if (control.checked) selectedKeys.add(row.key); else selectedKeys.delete(row.key);
              selectionChanged();
            });
            title.append(control, ' ');
            choices.push({...row, control});
          }
          title.append(row.title);
          const status = document.createElement('span');
          status.className = 'badge' + (['available','staged','applied','current'].includes(row.state) ? ' enabled' : '');
          status.textContent = row.label;
          heading.append(title, status);
          item.append(heading);
          const line = (value, className) => {
            if (!value) return;
            const p = document.createElement('p');
            if (className) p.className = className;
            p.textContent = value;
            item.append(p);
          };
          line('Installed ' + row.installed + (row.edition ? ' · Update ' + row.edition : '') +
            (row.state === 'staged' ? ' · Verified on disk' + (row.stagedBytes ? ' · ' + byteSize(row.stagedBytes) : '') :
              row.bytes ? ' · ' + byteSize(row.bytes) + ' download and additional storage' +
                (Number.isFinite(row.installedBytes) ? ' · ' + byteSize(row.installedBytes + row.bytes) + ' with both editions retained' : '') :
              Number.isFinite(row.installedBytes) ? ' · Installed size ' + byteSize(row.installedBytes) : ''));
          const nextCheck = row.periodic ? 'Next periodic check: ' + (schedule?.next_run ?
            schedule.next_run.replace('T',' ') + (schedule.time_zone ? ' (' + schedule.time_zone + ')' : '') : 'Unavailable') : 'Periodic checks disabled';
          line(['Update policy: ' + policyLabel(row.auto.policy), nextCheck, row.auto.next, row.auto.check,
            row.auto.attempt ? 'Last automatic attempt: ' + row.auto.attempt : '',
            'Last check: ' + timeLabel(row.checked),
            row.lastSuccessful ? 'Last successful check: ' + timeLabel(row.lastSuccessful) : ''].filter(Boolean).join(' · '), 'source-note');
          if (row.blocked) line('Update actions blocked by current source activity.');
          if (row.evidence && ['unknown','failed','disabled'].includes(row.state)) line(row.evidence);
          if (row.problem || row.job || row.replacement.error) {
            const action = row.job?.operation === 'publish-update' ? 'Publication' : row.job?.operation === 'automatic-update' ? 'Automatic update' : 'Download';
            line([row.problem, row.job ? action + ' ' + row.job.state + (row.job.detail ? ' · ' + row.job.detail : '') : '',
              row.replacement.error].filter(Boolean).join(' · '));
          }
          const transfer = transferStatus(row.replacement, true);
          if (row.state === 'active' && transfer) {
            const progress = document.createElement('progress');
            progress.max = 100;
            if (transfer.percent != null) progress.value = transfer.percent;
            progress.setAttribute('aria-label', (transfer.verification ? 'Verification' : 'Download') + ' progress for ' + row.title);
            item.append(progress);
            line(transfer.text);
          }
          const actions = document.createElement('div');
          actions.className = 'source-actions';
          const link = document.createElement('a');
          link.href = '/admin/sources#source-' + encodeURIComponent(row.sid);
          link.className = 'button';
          link.textContent = 'Source details';
          link.setAttribute('aria-label','Source details for ' + row.title);
          actions.append(link);
          if (row.canCheck) {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'button';
            button.dataset.checkSource = row.sid;
            button.textContent = 'Check for updates';
            button.setAttribute('aria-label','Check for updates for ' + row.title);
            button.addEventListener('click', () => checkSource(row.sid));
            actions.append(button);
          }
          item.append(actions);
          if (row.checkFeedback) line(row.checkFeedback, 'source-note');
          list.append(item);
        }
        if (!shown.length) {
          const item = document.createElement('li');
          item.className = 'empty';
          item.textContent = query || filter.value !== 'attention' ? 'No sources match the selected update filters.' :
            'No updates need attention. Everything checked is current.';
          list.append(item);
        }
        if (focused) choices.find(item => item.sid === focused)?.control.focus({preventScroll:true});
        if (focusedCheck) Array.from(list.querySelectorAll('[data-check-source]')).find(button => button.dataset.checkSource === focusedCheck)?.focus({preventScroll:true});
        selectionChanged();
      }

      async function refreshReview() {
        const seq = ++reviewRequest;
        refreshing = true;
        try {
          const [data, queue] = await Promise.all([request('/api/sources'), request('/api/acquisition-batch')]);
          if (seq !== reviewRequest) return;
          if (!Array.isArray(data.sources) || !Array.isArray(queue.jobs)) throw new Error('Update status is unavailable');
          catalog = data;
          jobs = queue.jobs;
          revision = catalog.revision;
          byId('updates-refresh-feedback').textContent = '';
          renderReview();
        } catch (error) {
          if (seq === reviewRequest) byId('updates-refresh-feedback').textContent = error.message + '. Showing last available information.';
        } finally {
          if (seq === reviewRequest) refreshing = false;
        }
      }

      function renderPause() {
        pause.disabled = changingPause || typeof paused !== 'boolean';
        pause.textContent = typeof paused !== 'boolean' ? 'Pause status unavailable' : paused ? 'Resume automatic updates' : 'Pause automatic updates';
        byId('updates-pause-feedback').textContent = paused === true
          ? 'New unattended downloads are paused; manual actions remain available.' : paused === false ? 'Automatic updates follow each source policy.' : '';
      }
      async function refreshSettings() {
        if (settingsBusy || changingPause) return;
        settingsBusy = true;
        try {
          const [next, state] = await Promise.allSettled([request('/api/update-schedule'), request('/api/automatic-update-pause')]);
          schedule = next.status === 'fulfilled' ? next.value : undefined;
          byId('updates-schedule').textContent = 'Next periodic check: ' + (schedule?.next_run ?
            schedule.next_run.replace('T',' ') + (schedule.time_zone ? ' (' + schedule.time_zone + ')' : '') : 'Unavailable');
          if (!changingPause) {
            paused = state.status === 'fulfilled' ? state.value.paused : undefined;
            renderPause();
          }
          renderReview();
        } finally { settingsBusy = false; }
      }
      pause.addEventListener('click', async () => {
        if (changingPause || typeof paused !== 'boolean') return;
        changingPause = true;
        renderPause();
        let error;
        try {
          const result = await request('/api/automatic-update-pause', {paused:!paused});
          paused = result.paused;
          await refreshReview();
        } catch (failure) { error = failure.message; paused = undefined; }
        finally {
          changingPause = false;
          renderPause();
          if (error) byId('updates-pause-feedback').textContent = error;
        }
      });

      async function submit(operation) {
        if (posting || checking()) return;
        const picked = selected().filter(item => item.operation === operation);
        if (!picked.length) return;
        const bytes = picked.reduce((sum, item) => sum + item.bytes, 0);
        const message = actionLabel(operation, picked.length) + '?' +
          (operation === 'download-update' ? ' Estimated download and additional storage: ' + byteSize(bytes) + '.'
            : ' Each source will keep its current publication setting.');
        if (!window.confirm(message)) return;
        posting = true;
        selectionChanged();
        try {
          const result = await request('/api/update-batch', {operation, revision,
            selection:Object.fromEntries(picked.map(item => [item.sid, item.digest]))});
          for (const item of picked) rejected.delete(item.sid);
          for (const [sid, message] of Object.entries(result.rejected)) rejected.set(sid, message);
          const queuedIds = Object.keys(result.queued);
          if (operation === 'download-update') queuedIds.forEach(sid => acceptedDownloads.add(sid));
          const failures = Object.keys(result.rejected).length;
          batchFeedback.textContent = queuedIds.length + ' queued' + (failures ? ' · ' + failures + ' need attention' : '');
          await refreshReview();
        } catch (error) {
          batchFeedback.textContent = error.message;
        } finally {
          posting = false;
          selectionChanged();
        }
      }

      async function checkSource(sid) {
        if (posting || checking()) return;
        individualChecks.add(sid);
        individualFeedback.set(sid, 'Checking publisher metadata…');
        renderReview();
        try {
          const result = await request('/api/update-check', {source_id:sid, revision});
          individualFeedback.set(sid, ({update_available:'Update available',up_to_date:'Up to date',
            no_newer_edition_listed:'No newer edition found',older_candidate:'Publisher lists an older edition',
            representation_changed:'Publisher file changed · newer edition unverified',representation_unchanged:'No change detected'}[result.state] || 'Update status inconclusive') +
            (result.evidence ? ' · ' + result.evidence : ''));
          await refreshReview();
        } catch (error) { individualFeedback.set(sid, error.message); }
        finally {
          individualChecks.delete(sid);
          renderReview();
        }
      }

      async function refreshSweep() {
        if (pendingChecks) return;
        pendingChecks = true;
        try {
          const result = await request('/api/update-sweep');
          if (!Array.isArray(result.checks)) return;
          if (result.state !== sweepState) {
            sweepState = result.state;
            const failures = result.checks.filter(item => item.state === 'unable_to_determine');
            sweepFeedback.textContent = {
              running:'Checking publisher metadata…', busy:'An update check is already running.',
              failed:'Could not check for updates.',
              completed:'Update check finished. ' + (failures.length === 1 ? 'Could not determine update status for 1 source.' :
                failures.length ? 'Could not determine update status for ' + failures.length + ' sources.' : '')
            }[sweepState] || '';
            byId('update-sweep-details').hidden = !failures.length;
            const sources = new Map((catalog?.sources || []).map(source => [source.source_id, source]));
            const items = failures.map(row => {
              const item = document.createElement('li'), title = document.createElement('strong'), reason = document.createElement('p');
              const source = sources.get(row.source_id);
              title.textContent = source?.profile?.title || row.source_id;
              reason.textContent = row.evidence || source?.update_check?.evidence || 'No comparison evidence was recorded for this check.';
              item.append(title, reason);
              return item;
            });
            byId('update-sweep-failures').replaceChildren(...items);
            if (sweepState === 'completed') {
              selectOnOpen = true;
              await refreshReview();
            }
          }
          selectionChanged();
        } catch (error) {
          if (sweepState === 'running' || startingSweep) sweepFeedback.textContent = error.message;
        } finally { pendingChecks = false; }
      }
      async function startSweep() {
        if (posting || checking()) return;
        startingSweep = true;
        selectionChanged();
        try {
          await request('/api/update-sweep', {confirm:true});
          sweepState = 'running';
          sweepFeedback.textContent = 'Checking publisher metadata…';
          await refreshSweep();
        } catch (error) { sweepFeedback.textContent = error.message; }
        finally { startingSweep = false; selectionChanged(); }
      }
      checkAll.addEventListener('click', startSweep);
      download.addEventListener('click', () => submit('download-update'));
      publish.addEventListener('click', () => submit('publish-update'));
      all.addEventListener('change', () => {
        for (const item of eligible()) {
          item.control.checked = all.checked;
          if (all.checked) selectedKeys.add(item.key); else selectedKeys.delete(item.key);
        }
        selectionChanged();
      });
      filter.addEventListener('change', renderReview);
      search.addEventListener('input', renderReview);
      refreshReview();
      refreshSweep();
      refreshSettings();
      window.setInterval(() => {
        if (document.hidden) return;
        if (!posting && !refreshing) refreshReview();
        refreshSweep();
      }, 4000);
      window.setInterval(() => { if (!document.hidden) refreshSettings(); }, 60000);
    })();
  </script>
  {% elif page == "settings" %}
  <script id="update-schedule-script">
    (() => {
      const byId = id => document.getElementById(id);
      const form = byId('update-schedule-form');
      const fields = form.querySelector('fieldset');
      const feedback = byId('update-schedule-feedback');
      async function schedule(settings) {
        const response = await axiomFetch('/api/update-schedule', settings ? {method:'POST', headers:{
          ...(window.axiomCsrfHeaders?.() || {}), 'Content-Type':'application/json'
        }, body:JSON.stringify(settings)} : {cache:'no-store'});
                if (response.status === 401) window.location.assign('/admin/login');
        const result = await axiomResponseJson(response);
        if (!response.ok) throw new Error(result.error || 'Update schedule unavailable');
        byId('update-interval').value = result.interval_days;
        byId('update-start').value = result.start_time;
        byId('update-time-zone').textContent = result.time_zone;
        byId('update-next-run').textContent = result.next_run ?
          result.next_run.replace('T', ' ') : 'Unavailable';
        fields.disabled = false;
      }
      form.addEventListener('submit', async event => {
        event.preventDefault();
        fields.disabled = true;
        try {
          await schedule({interval_days:byId('update-interval').valueAsNumber, start_time:byId('update-start').value});
          feedback.textContent = 'Update schedule saved.';
        } catch (error) {
          feedback.textContent = error.message;
          fields.disabled = false;
        }
      });
      const pause = byId('automatic-update-pause');
      const pauseFeedback = byId('automatic-update-feedback');
      let paused;
      async function refreshPause(value) {
        pause.disabled = true;
        try {
          const response = await axiomFetch('/api/automatic-update-pause', value === undefined ? {cache:'no-store'} : {
            method:'POST', headers:{...(window.axiomCsrfHeaders?.() || {}), 'Content-Type':'application/json'},
            body:JSON.stringify({paused:value})
          });
          const result = await axiomResponseJson(response);
          if (!response.ok) throw new Error(result.error || 'Automatic update pause unavailable');
          paused = result.paused;
          pause.textContent = paused ? 'Resume automatic updates' : 'Pause automatic updates';
          pauseFeedback.textContent = paused ? 'New unattended downloads are paused.' : 'Eligible sources are evaluated by the acquisition queue.';
        } catch (error) {
          pauseFeedback.textContent = error.message;
        } finally {
          pause.disabled = paused === undefined;
        }
      }
      pause.addEventListener('click', () => refreshPause(!paused));
      refreshPause();
      schedule().catch(error => { feedback.textContent = error.message; });
    })();
  </script>
  <script id="storage-settings-script">
    (() => {
      const byId = (id) => document.getElementById(id);
      const form = byId('storage-form');
      const fields = byId('storage-fields');
      const feedback = byId('storage-feedback');
      const root = byId('storage-root');
      const mode = byId('storage-mode');
      const mount = byId('storage-mount');
      const source = byId('storage-source');
      const minimum = byId('minimum-free');
      const errors = {
        storage_not_configured: 'Choose and save a storage root first.',
        required_mount_missing_or_replaced: 'The expected filesystem is missing or has been replaced.',
        read_only_filesystem: 'The filesystem is read-only.',
        nested_or_replaced_mount: 'A managed directory is on an unexpected mount.',
        storage_root_missing: 'The storage root does not exist.',
        symlink_not_allowed: 'Symbolic links are not allowed in managed paths.',
        storage_path_not_directory: 'A storage path is not a directory.',
        storage_not_writable: 'The application cannot write to the selected directory.',
        insufficient_capacity: 'Not enough free space for the configured minimum or selected content.',
        mount_changed_during_inspection: 'The mount changed during validation. Check again.',
        storage_permission_denied: 'The service account could not inspect this path. Check directory permissions.',
        stale_storage_handle: 'The filesystem reported a stale handle. Check the NFS server and mount.',
        storage_probe_timeout: 'The filesystem did not respond in time. Check the mount and storage server.',
        storage_io_error: 'Storage is unavailable or could not be inspected.'
      };
      function syncMode() {
        const required = mode.value === 'mounted';
        byId('mount-fields').hidden = !required;
        mount.disabled = source.disabled = !required;
        mount.required = source.required = required;
      }
      function size(bytes) {
        if (typeof bytes !== 'number' || !Number.isFinite(bytes)) return '—';
        const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB', 'PiB', 'EiB'];
        let value = bytes, unit = 0;
        while (value >= 1024 && unit < units.length - 1) { value /= 1024; unit++; }
        return value.toFixed(unit ? 2 : 0) + ' ' + units[unit];
      }
      function renderStatus(status) {
        const put = (id, value) => { byId(id).textContent = value || '—'; };
        put('status-ready', status.pending ? 'Checking storage…' : status.ready === true ? 'Ready (advisory)' :
          (status.error ? 'Not ready: ' + (errors[status.error] || status.error) : 'Not checked'));
        const operations = {validate_settings: 'Validate settings', inspect_mount: 'Inspect mount',
          inspect_path: 'Inspect path', check_access: 'Check write access', check_capacity: 'Check free space'};
        put('status-failure', [operations[status.operation], status.failed_path].filter(Boolean).join(' · '));
        put('status-root', status.root);
        put('status-mount', status.mount?.target);
        put('status-source', status.mount ? status.mount.type + ' · ' + status.mount.source : '');
        put('status-total', size(status.total_bytes));
        put('status-free', size(status.free_bytes));
        put('status-write', status.ready === true && status.write_ready === true ? 'Writable (advisory)' : 'Not verified');
        put('status-staging', status.paths?.staging);
        put('status-library', status.paths?.library);
      }
      async function json(url, options) {
        const response = await axiomFetch(url, {...options, cache: 'no-store'});
        if (response.status === 401) {
          window.location.assign('/admin/login');
          throw new Error('Administrator session expired. Sign in again.');
        }
        const body = await axiomResponseJson(response);
        if (!response.ok) throw new Error(body.error || 'Request failed (' + response.status + ')');
        return body;
      }
      async function loadOverview() {
        try {
          const overview = await json('/api/library-overview');
          byId('overview-size').textContent = size(overview.installed_bytes);
          byId('overview-total').textContent = overview.total_sources;
          byId('overview-installed').textContent = overview.installed_sources;
          byId('overview-enabled').textContent = overview.enabled_sources;
          byId('overview-disabled').textContent = overview.disabled_sources;
          const revision = byId('overview-revision');
          revision.textContent = overview.revision?.slice(0, 12) || 'Unavailable';
          revision.title = overview.revision || '';
        } catch (error) {
          byId('overview-feedback').textContent = error.message;
        }
      }
      loadOverview();
      async function statusCheck() {
        renderStatus({});
        try {
          let status = await json('/api/storage-status');
          for (let attempt = 0; status.pending && attempt < 8; attempt++) {
            renderStatus(status);
            await new Promise(resolve => setTimeout(resolve, 500));
            status = await json('/api/storage-status');
          }
          renderStatus(status);
          return status.ready === true;
        } catch (error) {
          renderStatus({error: error.message});
          return false;
        }
      }
      function populate(settings) {
        root.value = settings.storage_root;
        mode.value = settings.storage_mount ? 'mounted' : 'local';
        mount.value = settings.storage_mount;
        source.value = settings.storage_source;
        minimum.value = String(settings.minimum_free_bytes);
        syncMode();
      }
      async function load() {
        fields.disabled = true;
        feedback.textContent = 'Loading saved preferences…';
        try {
          populate(await json('/api/storage-settings'));
          const ready = await statusCheck();
          feedback.textContent = ready ? 'Saved preferences loaded.' : 'Saved preferences loaded; storage is not ready.';
        } catch (error) {
          renderStatus({error: error.message});
          feedback.textContent = 'Could not load saved preferences: ' + error.message + '. Enter a new configuration and save explicitly to replace it.';
        } finally {
          fields.disabled = false;
        }
      }
      mode.addEventListener('change', syncMode);
      byId('storage-refresh').addEventListener('click', load);
      form.addEventListener('submit', async (event) => {
        event.preventDefault();
        const bytes = Number(minimum.value || '0');
        if (!Number.isSafeInteger(bytes) || bytes < 0) {
          feedback.textContent = 'Minimum available bytes must be a non-negative whole number within the supported range.';
          return;
        }
        const settings = {storage_root: root.value.trim(),
          storage_mount: mode.value === 'mounted' ? mount.value.trim() : '',
          storage_source: mode.value === 'mounted' ? source.value.trim() : '',
          minimum_free_bytes: bytes, directories: ['staging', 'library']};
        fields.disabled = true;
        feedback.textContent = 'Saving preferences…';
        try {
          populate(await json('/api/storage-settings', {method: 'POST',
            headers: {...((typeof window !== 'undefined' && window.axiomCsrfHeaders?.()) || {}),'Content-Type': 'application/json'}, body: JSON.stringify(settings)}));
          const ready = await statusCheck();
          feedback.textContent = ready ? 'Preferences saved. Storage is ready (advisory).' :
            'Preferences saved, but storage is not ready. See the status below.';
        } catch (error) {
          feedback.textContent = 'Save failed: ' + error.message + '. Previously saved preferences were not confirmed changed.';
        } finally {
          fields.disabled = false;
        }
      });
      load();
    })();
  </script>
  {% if password_change_enabled %}
  <script id="admin-password-script">
    (() => {
      const byId = id => document.getElementById(id);
      const form = byId('password-form');
      const feedback = byId('password-feedback');
      const fields = byId('password-fields');
      form.addEventListener('submit', async event => {
        event.preventDefault();
        const current = byId('current-password'), next = byId('new-password'), confirm = byId('confirm-password');
        if (next.value !== confirm.value) {
          feedback.textContent = 'New passwords do not match.';
          return;
        }
        fields.disabled = true;
        feedback.textContent = 'Changing password…';
        try {
          const response = await axiomFetch('/api/admin/password', {
            method: 'POST', headers: {...((typeof window !== 'undefined' && window.axiomCsrfHeaders?.()) || {}),'Content-Type': 'application/json'},
            cache: 'no-store', body: JSON.stringify({current_password: current.value,
              new_password: next.value, confirm_password: confirm.value})
          });
          const result = await axiomResponseJson(response);
          if (!response.ok || result.changed !== true) throw new Error(result.error || 'Password change failed');
          feedback.textContent = 'Password changed. Reload the admin page and sign in with the new password. If your browser keeps the old credentials, close its session or use a private window.';
        } catch (error) {
          feedback.textContent = 'Could not confirm password change: ' + error.message;
        } finally {
          current.value = next.value = confirm.value = '';
          fields.disabled = false;
        }
      });
    })();
  </script>
  {% endif %}
  {% endif %}
<script id="header-update-dialog-script">
(() => {
  {{ transfer_helpers() }}
  const buttons=[...document.querySelectorAll('[data-header-updates]')], dialog=document.getElementById('update-dialog');
  const list=document.getElementById('update-dialog-list'), status=document.getElementById('update-dialog-status');
  const feedback=document.getElementById('update-dialog-feedback');
  const download=dialog.querySelector('[data-update-download]'), publish=dialog.querySelector('[data-update-publish]');
  let snapshot={{ header_state|tojson }}, busy=false, loading=false, timer, opener=null, rendered='';
  const choices=new Map();
  const key=r=>[r.source_id,r.operation,r.digest].join(':');
  const eligible=()=>snapshot.rows.filter(r=>r.operation&&r.digest);
  const selected=()=>eligible().filter(r=>choices.get(key(r)));
  function actions(){
    const picked=selected();
    for(const [control,operation,label] of [[download,'download-update','Download'],[publish,'publish-update','Publish verified']]){
      const count=picked.filter(r=>r.operation===operation).length;
      control.disabled=busy||!count;
      control.textContent=count?label+' '+count+(count===1?' update':' updates'):label+' selected';
    }
    for(const input of list.querySelectorAll('input')) input.disabled=busy;
  }
  function render(data){
    if(!Array.isArray(data.rows))throw Error('Invalid update status');
    snapshot=data;
    const header=data.header;
    if(!header)throw Error('Invalid update summary');
    const count=header.ready;
    for(const button of buttons){
      button.hidden=!data.rows.length;
      const suffix=header.detail?'· '+header.detail:'';
      const badge=header.count?'('+header.count+')':'';
      button.setAttribute('aria-label',header.count?[header.label,badge,suffix].filter(Boolean).join(' '):'Update activity');
      button.querySelector('[data-header-update-label]').textContent=header.label;
      button.querySelector('[data-header-update-count]').textContent=badge;
      button.querySelector('[data-header-update-detail]').textContent=suffix;
    }
    // One authoritative snapshot updates both the header and every source badge.
    // The separate source-catalog poll owns transfer details, not these badges.
    const bySource=new Map(data.rows.map(row=>[row.source_id,row]));
    for(const card of document.querySelectorAll('.source-card')){
      const badge=card.querySelector('[data-field="update-status"]');
      if(!badge)continue;
      const label=bySource.get(card.dataset.sourceId)?.label||'';
      if(badge.textContent!==label)badge.textContent=label;
      badge.hidden=!label;
    }
    if(!dialog.open)return;
    const keys=new Set(eligible().map(key));
    for(const k of choices.keys())if(!keys.has(k))choices.delete(k);
    for(const k of keys)if(!choices.has(k))choices.set(k,true);
    const signature=JSON.stringify(data.rows);
    if(signature!==rendered){
      rendered=signature;
      const focus=document.activeElement?.dataset.choice;
      list.replaceChildren();
      for(const row of data.rows){
        const li=document.createElement('li'), label=document.createElement(row.operation?'label':'strong');
        if(row.operation&&row.digest){
          const cb=document.createElement('input');cb.type='checkbox';cb.checked=choices.get(key(row));cb.dataset.choice=key(row);
          cb.addEventListener('change',()=>{choices.set(key(row),cb.checked);actions()});label.append(cb,' ');
        }
        label.append(row.title);li.append(label);
        const detail=document.createElement('p');
        detail.textContent=(row.installed_edition||'Installed edition unknown')+(row.candidate_edition?' → '+row.candidate_edition:'')+' · '+row.label;
        li.append(detail);
        const transfer=transferStatus(row.transfer,true);
        if(transfer){
          const p=document.createElement('p');p.textContent=transfer.text;li.append(p);
          if(Number.isFinite(transfer.percent)){const progress=document.createElement('progress');progress.max=100;progress.value=transfer.percent;progress.setAttribute('aria-label','Update progress for '+row.title);li.append(progress)}
        }
        if(row.error){const p=document.createElement('p');p.textContent=row.error;li.append(p)}
        list.append(li);
      }
      if(focus)[...list.querySelectorAll('input')].find(x=>x.dataset.choice===focus)?.focus();
    }
    status.textContent=data.rows.length?count+' ready for download or publication · '+header.active+' in progress · '+header.attention+' need review':'No updates currently need attention.';
    actions();
  }
  async function refresh(){
    if(loading)return;
    loading=true;clearTimeout(timer);
    try{
      const r=await axiomFetch('/api/update-status',{cache:'no-store'});
      if(r.status===401){location.assign('/admin/login');return}
      if(!r.ok)throw Error('Update status unavailable');
      render(await axiomResponseJson(r));
    }catch(e){status.textContent=e.message}
    finally{loading=false;if(!document.hidden)timer=setTimeout(refresh,5000)}
  }
  async function run(operation){
    if(busy)return;
    const selection=Object.fromEntries(selected().filter(r=>r.operation===operation).map(r=>[r.source_id,r.digest]));
    if(!Object.keys(selection).length)return;
    busy=true;actions();
    try{
      const r=await axiomFetch('/api/update-batch',{method:'POST',headers:{...(window.axiomCsrfHeaders?.()||{}),'Content-Type':'application/json'},body:JSON.stringify({operation,revision:snapshot.revision,selection})});
            if(r.status===401){location.assign('/admin/login');return}
      const data=await axiomResponseJson(r);
      if(!r.ok)throw Error(data.error||'Update request failed');
      const errors=Object.entries(data.rejected||{}).map(([id,message])=>(snapshot.rows.find(row=>row.source_id===id)?.title||id)+': '+message);
      feedback.textContent=Object.keys(data.queued||{}).length+' update jobs accepted.'+(errors.length?' '+errors.join(' · '):'');
      for(const row of selected())if(Object.hasOwn(data.queued||{},row.source_id))choices.set(key(row),false);
    }catch(e){feedback.textContent=e.message}
    finally{busy=false;rendered='';await refresh();actions()}
  }
  for(const button of buttons)button.addEventListener('click',()=>{opener=button;dialog.showModal();rendered='';render(snapshot);refresh()});
  dialog.querySelector('[data-update-dialog-close]').addEventListener('click',()=>dialog.close());
  dialog.addEventListener('click',e=>{if(e.target===dialog)dialog.close()});
  dialog.addEventListener('close',()=>opener?.focus());
  function selectAll(value){for(const row of eligible())choices.set(key(row),value);rendered='';render(snapshot)}
  dialog.querySelector('[data-update-select-all]').addEventListener('click',()=>selectAll(true));
  dialog.querySelector('[data-update-select-none]').addEventListener('click',()=>selectAll(false));
  download.addEventListener('click',()=>run('download-update'));publish.addEventListener('click',()=>run('publish-update'));
  document.addEventListener('visibilitychange',()=>{clearTimeout(timer);if(!document.hidden)refresh()});
  window.axiomRefreshUpdateStatus=refresh;
  refresh();
})();
</script>
<script>
// The parent card is the only visible map administration entry. Overlay
// records retain their existing source IDs, acquisition jobs and publication.
(() => {
  {{ transfer_helpers() }}
  const manager = document.querySelector('[data-map-overlays]');
  if (!manager) return;
  const regions = {
    'Alabama':[-89,30,-85,35],'Alaska':[-180,51,-129,72],'Arizona':[-115,31,-109,37],
    'Arkansas':[-95,33,-89,37],'California':[-125,32,-114,42],'Colorado':[-109,37,-102,41],
    'Connecticut':[-74,41,-71,43],'Delaware':[-76,38,-75,40],'District of Columbia':[-78,38,-76,40],
    'Florida':[-88,24,-80,32],'Georgia':[-86,30,-80,35],'Hawaii':[-161,18,-154,23],
    'Idaho':[-118,42,-111,49],'Illinois':[-92,37,-87,43],'Indiana':[-88,37,-84,42],
    'Iowa':[-97,40,-90,44],'Kansas':[-103,37,-94,40],'Kentucky':[-90,36,-81,40],
    'Louisiana':[-94,28,-88,34],'Maine':[-72,43,-66,48],'Maryland':[-80,37,-75,40],
    'Massachusetts':[-74,41,-69,43],'Michigan':[-91,41,-82,49],'Minnesota':[-98,43,-89,50],
    'Mississippi':[-92,30,-88,35],'Missouri':[-96,35,-89,41],'Montana':[-117,44,-104,49],
    'Nebraska':[-105,40,-95,43],'Nevada':[-120,35,-114,42],'New Hampshire':[-73,42,-70,46],
    'New Jersey':[-75,38,-73,42],'New Mexico':[-109,31,-103,37],'New York':[-80,40,-71,46],
    'North Carolina':[-85,33,-75,37],'North Dakota':[-104,45,-96,49],'Ohio':[-85,38,-80,42],
    'Oklahoma':[-103,33,-94,37],'Oregon':[-125,42,-116,47],'Pennsylvania':[-81,39,-74,43],
    'Rhode Island':[-72,41,-71,42],'South Carolina':[-84,32,-78,35],'South Dakota':[-104,42,-96,46],
    'Tennessee':[-91,34,-81,37],'Texas':[-107,25,-93,37],'Utah':[-114,37,-109,42],
    'Vermont':[-74,42,-71,46],'Virginia':[-84,36,-75,40],'Washington':[-125,45,-116,49],
    'West Virginia':[-83,37,-77,41],'Wisconsin':[-93,42,-86,47],'Wyoming':[-111,41,-104,45],
    'Puerto Rico':[-68,17,-65,19],'US Virgin Islands':[-65,17,-64,19],
    'Guam':[144,13,145,14],'Northern Mariana Islands':[145,14,146,21],
    'American Samoa':[-172,-15,-168,-11]
  };
  const region = manager.querySelector('[data-overlay-region]');
  for (const name of Object.keys(regions).sort()) region.add(new Option(name, name));
  const role = manager.querySelector('[data-overlay-role]');
  const search = manager.querySelector('[data-overlay-search]');
  const results = manager.querySelector('[data-overlay-results]');
  const feedback = manager.querySelector('[data-overlay-feedback]');
  const choices = new Set();
  let products = [], snapshot = null, busy = false, hasSearched = false;
  const alternatives = manager.querySelector('[data-overlay-alternatives]');
  const selectionStatus = manager.querySelector('[data-overlay-selection-status]');
  async function responseJson(response,context) {
    const data=await axiomResponseJson(response);
    if(!response.ok){const error=Error(data.error||context+' failed (HTTP '+response.status+')');error.status=response.status;throw error}
    return data;
  }
  // Poll only map overlay records: the general source catalog computes costly verification
  // profiles for every acquisition and should not be refreshed every five seconds here.
  const get = async () => responseJson(await axiomFetch('/api/map-overlay-status',
    {cache:'no-store'}),'Map overlay status refresh');
  async function post(url, body, context='Map overlay operation', extraHeaders={}) {
    const response = await axiomFetch(url,{method:'POST',headers:{...window.axiomCsrfHeaders(), 'Content-Type':'application/json',...extraHeaders},body:JSON.stringify(body)});
    return responseJson(response,context);
  }
  const installed = () => (snapshot?.sources||[]).filter(s=>s.configuration?.map_overlay);
  const known = product => installed().find(s=>s.configuration.source_url===product.url);
  const identifier = product => known(product)?.source_id || 'map-'+product.role+'-'+product.id.slice(0,20);
  const fmt = bytes => Number.isFinite(bytes) && bytes>0 ?
    (bytes>=1073741824?(bytes/1073741824).toFixed(2)+' GiB':(bytes/1048576).toFixed(1)+' MiB') : 'size unavailable';
  const trailRegion = title => (title.match(/\bfor ([^(]+?) \(published /i)||[])[1]?.trim() || '';
  const coverageKey = product => {
    const bounds=product.bounds||{};
    const values=[bounds.minX,bounds.minY,bounds.maxX,bounds.maxY].map(Number);
    return values.every(Number.isFinite)?values.join(','):
      product.title.replace(/\s+(GeoPackage|FileGDB|Shapefile)$/i,'').toLowerCase();
  };
  function preferredProducts() {
    const groups=new Map();
    for(const product of products) {
      const key=coverageKey(product);
      if(!groups.has(key))groups.set(key,[]);
      groups.get(key).push(product);
    }
    return [...groups.values()].map(options=>
      options.find(known)||options.find(p=>p.format==='GeoPackage')||options[0]);
  }
  const active = source => source?.acquisition?.status_unconfirmed === true || source?.acquisition?.active === true ||
    ['queued','downloading','verifying','retrying','publishing'].includes(source?.acquisition?.state);
  function eligible(sid,operation) {
    const source=installed().find(s=>s.source_id===sid);
    const product=products.find(p=>identifier(p)===sid);
    if(operation==='download')return !!product && (!source || (!source.installed_verified&&!active(source)));
    if(operation==='publish')return !!source && (source.replacement?.state==='verified' ||
      (source.installed_verified&&!source.publication?.published));
    if(operation==='update')return !!source?.installed_verified && !source?.replacement?.state;
    return !!source && !active(source);
  }
  function updateButtons() {
    const selected=[...choices];
    selectionStatus.textContent=selected.length+' selected'+(selected.length?
      ' · '+selected.filter(id=>eligible(id,'download')).length+' ready to download'+
      ' · '+selected.filter(id=>eligible(id,'publish')).length+' ready to publish':'');
    for(const button of manager.querySelectorAll('[data-overlay-bulk]')) {
      const operation=button.dataset.overlayBulk;
      const count=selected.filter(id=>eligible(id,operation)).length;
      button.disabled=busy||!count;
      button.textContent=({download:'Download',publish:'Publish',update:'Update',remove:'Remove'}[operation])+
        ' selected'+(count?' ('+count+')':'');
    }
    manager.querySelector('[data-overlay-select-all]').disabled=busy||!results.querySelector('input[type=checkbox]');
    manager.querySelector('[data-overlay-select-none]').disabled=busy||!choices.size;
    manager.querySelector('[data-overlay-find]').disabled=busy;
    region.disabled=busy;role.disabled=busy;
  }
  function render() {
    const filter=search.value.trim().toLowerCase();
    results.replaceChildren();
    results.hidden=false;
    const matching=products.filter(product=>trailRegion(product.title).toLowerCase()===region.value.toLowerCase());
    const defaults=[];
    if(!alternatives.checked) {
      const groups=new Map();
      for(const product of matching) {
        const key=coverageKey(product);
        if(!groups.has(key))groups.set(key,[]);
        groups.get(key).push(product);
      }
      for(const options of groups.values())
        defaults.push(options.find(known)||options.find(p=>p.format===preferredFormat(p))||options[0]);
    }
    const visible=alternatives.checked?matching:defaults;
    const entries = [...visible.map(product=>({product,source:known(product)}))];
    for(const source of installed())if(source.configuration.map_overlay===role.value &&
      (!region.value || source.configuration.map_region===region.value ||
        source.profile.title.toLowerCase().includes(region.value.toLowerCase())) &&
      !entries.some(entry=>entry.source?.source_id===source.source_id))
      entries.push({source,product:null});
    for(const entry of entries) {
      const {product,source}=entry;
      const title=product?product.title:source.profile.title;
      if(filter && !title.toLowerCase().includes(filter) &&
         !(source?.profile?.edition||'').toLowerCase().includes(filter))continue;
      const sid=source?.source_id||identifier(product);
      const row=document.createElement('div');
      row.className='layer-option';
      row.style.cssText='padding:.5rem 0;border-top:1px solid var(--line)';
      const label=document.createElement('label');
      const checkbox=document.createElement('input');
      checkbox.type='checkbox';checkbox.checked=choices.has(sid);checkbox.value=sid;
      checkbox.addEventListener('change',()=>{
        if(checkbox.checked)choices.add(sid);else choices.delete(sid);
        updateButtons();
      });
      label.append(checkbox,document.createTextNode(' '+title));
      const note=document.createElement('small');
      note.style.cssText='display:block;margin-left:1.5rem;color:var(--muted)';
      const state=source?.replacement?.state?'Update: '+source.replacement.state:
        source?.publication?.published?'Published':source?.installed_verified?'Installed · ready to publish':
        source?.acquisition?.state==='verifying'&&source.acquisition.conversion_stage?
          'Converting: '+source.acquisition.conversion_stage:
        source?.acquisition?.state==='queued'?'Download queued':
        source?.acquisition?.state==='downloading'?'Downloading':
        source?.acquisition?.state==='failed'?'Failed':
        source?.acquisition?.state||'Not downloaded';
      note.textContent=[product?.role||source?.configuration?.map_overlay,product?.format,
        'Download '+fmt(product?.size),source?.artifact?.bytes&&'Installed '+fmt(source.artifact.bytes),
        state,source?.acquisition?.active&&source.acquisition?.expected_bytes>0&&
          'Transferred '+fmt(source.acquisition.downloaded_bytes)+' / '+fmt(source.acquisition.expected_bytes),
        source?.acquisition?.detail&&!source.installed_verified&&source.acquisition.detail,
        source?.replacement?.error,product?.published||source?.profile?.edition]
        .filter(Boolean).join(' · ');
      row.append(label,note);results.append(row);
    }
    if(!entries.length)results.textContent='No matching packages. Choose a region and find products.';
    updateButtons();
  }
  let statusRequest=null, statusFailureCount=0, nextStatusRefresh=0;
  function refresh(){
    if(statusRequest)return statusRequest;
    statusRequest=(async()=>{
      try{
        snapshot=await get();
        statusFailureCount=0;
        nextStatusRefresh=0;
        render();
        return snapshot;
      }catch(error){
        statusFailureCount=Math.min(statusFailureCount+1,5);
        nextStatusRefresh=Date.now()+Math.min(60000,5000*(2**(statusFailureCount-1)));
        throw error;
      }finally{statusRequest=null}
    })();
    return statusRequest;
  }
  search.addEventListener('input',render);
  alternatives.addEventListener('change',render);
  function changeRegion(){products=[];choices.clear();hasSearched=false;render()}
  role.addEventListener('change',changeRegion);
  region.addEventListener('change',changeRegion);
  manager.querySelector('[data-overlay-select-all]').addEventListener('click',()=>{
    for(const input of results.querySelectorAll('input[type=checkbox]'))choices.add(input.value);
    render();
  });
  manager.querySelector('[data-overlay-select-none]').addEventListener('click',()=>{choices.clear();render()});
  manager.querySelector('[data-overlay-find]').addEventListener('click',async()=>{
    if(busy)return;
    if(!region.value){feedback.textContent='Choose a state or territory first.';return}
    const requestedRegion=region.value;
    feedback.textContent='Searching official USGS trail products…';
    try {
      const response=await axiomFetch('/api/map-products?'+new URLSearchParams({
        role:'trails',bbox:regions[requestedRegion].join(',')}));
      const data=await responseJson(response,'USGS product search');
      if(region.value!==requestedRegion)return;
      products=data.products;
      choices.clear();
      hasSearched=true;
      const regional=products.filter(product=>trailRegion(product.title).toLowerCase()===region.value.toLowerCase());
      feedback.textContent=regional.length+' '+region.value+' trail products found'+
        (products.length>=2000?' (catalog result limit reached)':'')+
        '. Multiple file formats may represent the same coverage.';
      await refresh();
    } catch(error){feedback.textContent=error.message}
  });
  async function act(action,sid,extra={}) {
    return post('/api/action',{action,source_id:sid,revision:snapshot.revision,...extra});
  }
  async function create(product,packageRegion=region.value){
    const source_id=identifier(product);
    const fields={format:'zip',title:(product.title+' — '+product.role).slice(0,512),
      source_url:product.url,publisher:'US Geological Survey',edition:product.published||product.updated||'',
      license:'USGS public domain; retain contributor attribution. Coverage does not establish public access or safety.',
      provenance:('USGS TNM product '+product.id+'; published '+product.published+'; '+product.url).slice(0,512),
      map_overlay:product.role,map_overlay_layer:product.role,
      map_region:packageRegion,
      map_input_layer:'Trans_TrailSegment',
      update_method:'gis',update_policy:'notify'};
    let created;
    try{
      created=await post('/api/sources',{operation:'add',source_id,fields,revision:snapshot.revision},
        'Adding '+packageRegion+' overlay package',{'X-Axiom-Overlay-Summary':'1'});
    }catch(error){
      if(error.status!==504)throw error;
      await refresh();
      const reconciled=installed().find(item=>item.source_id===source_id);
      if(!reconciled)throw Error('Adding the '+packageRegion+' package timed out and its result is not yet visible. Refresh status before retrying.');
      return reconciled;
    }
    snapshot.revision=created.revision;
    const source={source_id,configuration:fields,profile:{title:fields.title,edition:fields.edition,publisher:fields.publisher},
      installed_verified:false,publication:{published:false},acquisition:{active:false,state:'idle'}};
    snapshot.sources.push(source);
    return source;
  }
  manager.querySelectorAll('[data-overlay-bulk]').forEach(button=>button.addEventListener('click',async()=>{
    if(busy||!choices.size){feedback.textContent='Select one or more packages first.';return}
    const operation=button.dataset.overlayBulk;
    const selected=[...choices].filter(sid=>eligible(sid,operation));
    const selectedProducts=new Map(selected.map(sid=>[sid,products.find(p=>identifier(p)===sid)]));
    const requestedRegion=region.value;
    if(operation==='remove'&&!confirm('Remove '+selected.length+' selected regional packages and their downloaded files?'))return;
    if(operation==='download'&&!confirm('Download '+selected.length+' selected regional packages? Review available storage first.'))return;
    if(operation==='publish'&&!confirm('Publish selected verified regions? Confirm the recorded USGS rights and contributor attribution.'))return;
    busy=true;
    manager.setAttribute('aria-busy','true');updateButtons();
    try{
      await refresh();
      let done=0;
      for(const sid of selected){
        let source=installed().find(s=>s.source_id===sid);
        const product=selectedProducts.get(sid);
        feedback.textContent=operation+' '+(done+1)+' of '+selected.length+': '+(source?.profile.title||product?.title||sid);
        try{
          if(operation==='download'){
            if(!source){if(!product)throw Error('Select an official product first'); source=await create(product,requestedRegion)}
            if(!source.installed_verified){
              const state=source.acquisition?.state;
              const complete=source.acquisition?.retained===true &&
                Number.isSafeInteger(source.acquisition?.expected_bytes) &&
                source.acquisition.expected_bytes>=96 &&
                source.acquisition.downloaded_bytes===source.acquisition.expected_bytes;
              try{
                await act(complete&&['failed','paused','interrupted'].includes(state)?'zim-revalidate':
                  state==='failed'?'zim-retry':state==='paused'||state==='interrupted'?'zim-resume':'zim-download',sid);
                source.acquisition={...(source.acquisition||{}),active:false,state:'accepted',status_unconfirmed:true,
                  detail:'Download request accepted; waiting for server status.'};
              }catch(error){
                if(error.status!==504)throw error;
                await refresh();
                source=installed().find(item=>item.source_id===sid);
                if(!source||(!active(source)&&!source.installed_verified))
                  throw Error('The server timed out starting this package; its status is uncertain. Refresh status before retrying.');
              }
            }
          }else if(!source)throw Error('Package has not been added');
          else if(operation==='publish'){
            if(source.replacement?.state==='verified')
              await act('zim-replacement-activate',sid,{confirm_restart:true,expected_replacement:source.replacement.review_token});
            else if(source.installed_verified&&!source.publication?.published)
              await post('/api/publication',{source_id:sid,enabled:true,acknowledge_rights:true,revision:snapshot.revision});
            else if(!source.installed_verified)throw Error('Download and verify before publishing');
          }else if(operation==='update'){
            if(!source.installed_verified)throw Error('Install this region first');
            const check=await post('/api/update-check',{source_id:sid,revision:snapshot.revision});
            if(check.state==='update_available'){
              await act('zim-replacement-update',sid,{candidate_sha256:check.candidate_token});
            }else if(check.state!=='up_to_date')throw Error(check.evidence||'Update status unavailable');
          }else if(operation==='remove'){
            if(source.acquisition?.active)throw Error('Stop the active acquisition first');
            const replacement=source.replacement;
            if(['downloading','retrying','verifying','cancelling'].includes(replacement?.state))
              throw Error('Stop the active regional update first');
            if(['verified','rolled_back'].includes(replacement?.state)&&replacement.sha256)
              await act('zim-replacement-delete-verified',sid,
                {candidate_sha256:replacement.sha256,confirm:true});
            else if(['prepared','failed','interrupted','cancelled'].includes(replacement?.state))
              await act('zim-replacement-discard',sid);
            if(source.installed_verified){
              const plan=await act('delete-downloaded-files',sid);
              await act('delete-downloaded-files',sid,{confirmation:plan.confirmation});
            }else if(['paused','failed','interrupted'].includes(source.acquisition?.state)&&
              source.acquisition?.downloaded_bytes>0){
              await act('zim-cancel',sid);
            }
            await post('/api/sources',{operation:'remove',source_id:sid,fields:{},revision:snapshot.revision});
          }
          // Count accepted work before refreshing; a transient status error
          // must not make an accepted request appear to have failed.
          done++;choices.delete(sid);
          await refresh();
        }catch(error){feedback.textContent='Stopped after '+done+' packages were accepted. Refresh status before retrying. '+error.message;return}
      }
      feedback.textContent=done+' request'+(done===1?'':'s')+' accepted. Follow each row below for download, conversion and publication status.';
    }catch(error){feedback.textContent=error.message}
    finally{
      busy=false;manager.removeAttribute('aria-busy');
      try{await refresh()}
      catch(error){feedback.textContent='Could not refresh map overlay status: '+error.message}
      updateButtons();
    }
  }));
  refresh().catch(error=>{feedback.textContent=error.message});
  const pollOverlayStatus=()=>{
    if(document.hidden||!manager.open||busy||Date.now()<nextStatusRefresh)return;
    refresh().catch(()=>{});
  };
  setInterval(pollOverlayStatus,5000);
  document.addEventListener('visibilitychange',()=>{
    if(!document.hidden)pollOverlayStatus();
  });
})();
</script>
<script src="/api/update-notifications.js" data-scope="admin"></script></body>
</html>
