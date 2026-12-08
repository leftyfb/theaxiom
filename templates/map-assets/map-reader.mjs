import * as maplibregl from './maplibre-gl.mjs';
const element = document.getElementById('map');
const message = document.getElementById('map-error');
const panel = document.getElementById('map-layers');
const legend = document.getElementById('map-layer-legend');
const attribution = document.getElementById('map-attribution');
const attributionBody = document.getElementById('map-overlay-attribution');
function closeAttribution() {
    attribution.open = false;
    attribution.querySelector('summary').focus();
}
document.getElementById('map-attribution-close').addEventListener('click', closeAttribution);
attribution.addEventListener('keydown', event => {
    if (event.key === 'Escape' && attribution.open) {
        event.preventDefault();
        closeAttribution();
    }
});
function appendProvenance(parent, text) {
    // Treat catalog metadata as text; only validated HTTP(S) URLs become links.
    const parts = String(text || '').split(/(https?:\/\/[^\s;<>]+)/gi);
    for (const part of parts) {
        if (/^https?:\/\//i.test(part)) {
            try {
                const url = new URL(part);
                if (['https:', 'http:'].includes(url.protocol) && !url.username && !url.password) {
                    const link = document.createElement('a');
                    link.href = url.href;
                    link.textContent = part;
                    link.target = '_blank';
                    link.rel = 'noopener noreferrer';
                    parent.append(link);
                    continue;
                }
            } catch (_) { /* Preserve malformed metadata as plain text. */ }
        }
        parent.append(document.createTextNode(part));
    }
}
function renderAttribution(groups, activeGroups) {
    attributionBody.replaceChildren();
    const active = groups.filter(group => activeGroups.has(group.key));
    if (!active.length) {
        const empty = document.createElement('p');
        empty.textContent = 'No additional overlays enabled.';
        attributionBody.append(empty);
        return;
    }
    for (const group of active) {
        const heading = document.createElement('h3');
        heading.textContent = group.provider + ' · ' + (group.role === 'trails' ? 'Trails' : group.role);
        attributionBody.append(heading);
        const seen = new Set();
        for (const overlay of group.overlays) {
            const key = JSON.stringify([overlay.coverage, overlay.edition, overlay.attribution]);
            if (seen.has(key)) continue;
            seen.add(key);
            const row = document.createElement('article');
            const title = document.createElement('strong');
            title.textContent = overlay.coverage || overlay.title;
            row.append(title);
            if (overlay.edition) {
                const edition = document.createElement('p');
                edition.textContent = 'Edition: ' + overlay.edition;
                row.append(edition);
            }
            if (overlay.attribution && overlay.attribution !== group.provider) {
                const provenance = document.createElement('p');
                appendProvenance(provenance, overlay.attribution);
                row.append(provenance);
            }
            attributionBody.append(row);
        }
    }
}
const osmIds = {paths: ['axiom-paths', 'axiom-path-names'], cycling: ['axiom-cycleways']};
const paint = {
    trails: {'line-color': '#ad3550', 'line-width': 2.5, 'line-dasharray': [3, 1]},
};
// Ordinary OSM paths and cycleways are not verified marked routes.
export function trailStyleLayers() {
    const paths = ['all', ['==', ['geometry-type'], 'LineString'],
        ['in', ['get', 'kind_detail'], ['literal', ['path', 'track', 'bridleway', 'steps']]]];
    const cycles = ['all', ['==', ['geometry-type'], 'LineString'],
        ['==', ['get', 'kind_detail'], 'cycleway']];
    const base = {source: 'protomaps', 'source-layer': 'roads', minzoom: 12};
    return [
        {...base, id: 'axiom-paths', type: 'line', filter: paths,
            layout: {visibility: 'none', 'line-cap': 'round', 'line-join': 'round'},
            paint: {'line-color': '#17643e', 'line-width': ['interpolate', ['linear'], ['zoom'], 12, 1.5, 16, 3, 20, 5], 'line-dasharray': [2, 1]}},
        {...base, id: 'axiom-cycleways', type: 'line', filter: cycles,
            layout: {visibility: 'none', 'line-cap': 'round', 'line-join': 'round'},
            paint: {'line-color': '#244fbd', 'line-width': ['interpolate', ['linear'], ['zoom'], 12, 1.5, 16, 3, 20, 5], 'line-dasharray': [1, 1]}},
        {...base, id: 'axiom-path-names', type: 'symbol', minzoom: 14,
            filter: ['all', paths, ['any', ['has', 'name'], ['has', 'name:en']]],
            layout: {visibility: 'none', 'symbol-placement': 'line', 'text-field': ['coalesce', ['get', 'name:en'], ['get', 'name'], ''], 'text-size': 12, 'text-font': ['Noto Sans Regular']},
            paint: {'text-color': '#164a34', 'text-halo-color': '#ffffff', 'text-halo-width': 1.5}}
    ];
}
export function overlayGroups(overlays) {
    const groups = new Map();
    for (const overlay of overlays) {
        const role = overlay.role || 'other';
        const provider = overlay.provider || 'Other';
        const key = role + ':' + provider;
        if (!groups.has(key)) groups.set(key, {key, role, provider, overlays: []});
        groups.get(key).overlays.push(overlay);
    }
    return [...groups.values()];
}
function fail() {
    message.hidden = false;
    message.textContent = 'The offline map could not be loaded. Check that the map is published and WebGL is enabled.';
}
try {
    const url = new URL(element.dataset.archive, window.location.origin).href;
    const protocol = new window.pmtiles.Protocol();
    maplibregl.addProtocol('pmtiles', protocol.tile);
    const p = new window.pmtiles.PMTiles(url);
    protocol.add(p);
    const header = await p.getHeader();
    const response = await fetch('/api/map-assets/style.json');
    if (!response.ok) throw new Error('Map style unavailable');
    const style = await response.json();
    style.sources.protomaps.url = 'pmtiles://' + url;
    const firstLabel = style.layers.findIndex(layer => layer.type === 'symbol');
    style.layers.splice(firstLabel < 0 ? style.layers.length : firstLabel, 0, ...trailStyleLayers());
    const overlays = JSON.parse(element.dataset.overlays || '[]');
    const groups = overlayGroups(overlays);
    for (const overlay of overlays) {
        const archive = new URL(overlay.archive, window.location.origin).href;
        const source = 'overlay-' + overlay.id;
        style.sources[source] = {type: 'vector', url: 'pmtiles://' + archive,
            attribution: String(overlay.provider || 'Overlay data').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))};
        style.layers.push({id: source + '-line', type: 'line', source, 'source-layer': overlay.layer,
            layout: {visibility: 'none', 'line-cap': 'round', 'line-join': 'round'},
            paint: paint[overlay.role] || {'line-color': '#8050a0', 'line-width': 2}});
    }
    const map = new maplibregl.Map({container: element, style, center: [header.centerLon, header.centerLat],
        zoom: header.centerZoom, maxZoom: 20, attributionControl: true});
    map.addControl(new maplibregl.NavigationControl(), 'top-right');
    map.addControl(new maplibregl.ScaleControl());
    if (window.isSecureContext && navigator.geolocation) {
        map.addControl(new maplibregl.GeolocateControl({
            positionOptions: {enableHighAccuracy: true}, fitBoundsOptions: {maxZoom: 16},
            trackUserLocation: true, showAccuracyCircle: true, showUserLocation: true
        }), 'top-right');
    }
    function positionLayers() {
        const location = document.querySelector('.maplibregl-ctrl-geolocate');
        const navigation = document.querySelector('.maplibregl-ctrl-top-right');
        const bottom = (location || navigation)?.getBoundingClientRect().bottom;
        if (bottom) panel.style.top = Math.ceil(bottom + window.scrollY + 10) + 'px';
    }
    requestAnimationFrame(positionLayers);
    window.addEventListener('resize', positionLayers);
    map.on('error', fail);
    map.once('load', () => {
        const options = document.getElementById('map-layer-options');
        const activeGroups = new Set();
        function renderLegend() {
            legend.replaceChildren();
            for (const input of options.querySelectorAll('input:checked')) {
                const row = document.createElement('li');
                row.className = 'legend-' + input.dataset.role;
                row.textContent = input.dataset.label;
                legend.append(row);
            }
            legend.hidden = !legend.children.length;
        }
        function option(role, label, ids, detail, initially = false, groupKey = null) {
            const item = document.createElement('div');
            item.className = 'layer-option';
            const wrapper = document.createElement('label');
            const input = document.createElement('input');
            input.type = 'checkbox';
            input.dataset.role = role;
            input.dataset.label = label;
            wrapper.append(input, document.createTextNode(' ' + label));
            item.append(wrapper);
            if (detail) {
                const more = document.createElement('small');
                more.textContent = detail;
                item.append(more);
            }
            input.addEventListener('change', () => {
                for (const id of ids) map.setLayoutProperty(id, 'visibility', input.checked ? 'visible' : 'none');
                panel.dataset.enabled = String(options.querySelectorAll('input:checked').length);
                if (groupKey) {
                    if (input.checked) activeGroups.add(groupKey);
                    else activeGroups.delete(groupKey);
                }
                renderAttribution(groups, activeGroups);
                renderLegend();
            });
            options.append(item);
            if (initially) { input.checked = true; input.dispatchEvent(new Event('change')); }
        }
        option('paths', 'OSM walking paths', osmIds.paths, 'Ordinary mapped paths and tracks; access is not verified.');
        option('cycling', 'OSM cycling paths', osmIds.cycling, 'Mapped cycleways; marked cycling routes are not identified.');
        for (const group of groups) {
            const name = ({trails: 'Trails'}[group.role] || group.role) + ' · ' + group.provider;
            option(group.role, name, group.overlays.map(o => 'overlay-' + o.id + '-line'),
                group.overlays.length + ' installed region' + (group.overlays.length === 1 ? '' : 's') + ': ' +
                group.overlays.map(o => o.coverage || o.title).join(', ') +
                '. ' + [...new Set(group.overlays.map(o => o.edition).filter(Boolean))].join(', '),
                group.overlays.some(o => o.id === element.dataset.selectedOverlay), group.key);
        }
        renderAttribution(groups, activeGroups);
        renderLegend();
    });
    map.once('idle', () => { element.dataset.ready = 'true'; });
} catch (error) { fail(); }
