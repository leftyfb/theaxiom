import * as maplibregl from './maplibre-gl.mjs';
const element = document.getElementById('map');
const message = document.getElementById('map-error');
const toggle = document.getElementById('map-trails');
const legend = document.getElementById('map-trail-legend');
const trailLayers = ['axiom-paths', 'axiom-cycleways', 'axiom-path-names'];

// Protomaps v4 stores ordinary paths and tracks in roads, not a hiking
// route catalog. Do not infer access, surface, difficulty or route membership.
export function trailStyleLayers() {
    const paths = ['all', ['==', ['geometry-type'], 'LineString'],
        ['in', ['get', 'kind_detail'], ['literal', ['path', 'track', 'bridleway', 'steps']]]];
    const cycles = ['all', ['==', ['geometry-type'], 'LineString'],
        ['==', ['get', 'kind_detail'], 'cycleway']];
    const base = {source: 'protomaps', 'source-layer': 'roads', minzoom: 12};
    return [
        {...base, id: trailLayers[0], type: 'line', filter: paths,
            layout: {visibility: 'none', 'line-cap': 'round', 'line-join': 'round'},
            paint: {'line-color': '#17643e', 'line-width': ['interpolate', ['linear'], ['zoom'], 12, 1.5, 16, 3, 20, 5],
                'line-dasharray': [2, 1]}},
        {...base, id: trailLayers[1], type: 'line', filter: cycles,
            layout: {visibility: 'none', 'line-cap': 'round', 'line-join': 'round'},
            paint: {'line-color': '#244fbd', 'line-width': ['interpolate', ['linear'], ['zoom'], 12, 1.5, 16, 3, 20, 5],
                'line-dasharray': [1, 1]}},
        {...base, id: trailLayers[2], type: 'symbol', minzoom: 14,
            filter: ['all', ['any', paths, cycles], ['any', ['has', 'name'], ['has', 'name:en']]],
            layout: {visibility: 'none', 'symbol-placement': 'line', 'text-field': ['coalesce', ['get', 'name:en'], ['get', 'name'], ''],
                'text-size': 12, 'text-font': ['Noto Sans Regular']},
            paint: {'text-color': '#164a34', 'text-halo-color': '#ffffff', 'text-halo-width': 1.5}}
    ];
}
function fail() { message.hidden = false; message.textContent = 'The offline map could not be loaded. Check that the map is published and WebGL is enabled.'; }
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
    // Keep the existing archive, attribution and standard style unchanged.
    // Insert the trail overlay below the original labels where possible.
    const firstLabel = style.layers.findIndex(layer => layer.type === 'symbol');
    style.layers.splice(firstLabel < 0 ? style.layers.length : firstLabel, 0, ...trailStyleLayers());
    const overlays = JSON.parse(element.dataset.overlays || '[]');
    for (const overlay of overlays) {
        const archive = new URL(overlay.archive, window.location.origin).href;
        style.sources['overlay-' + overlay.id] = {type: 'vector', url: 'pmtiles://' + archive,
            attribution: overlay.title};
        const id = 'overlay-' + overlay.id + '-line';
        style.layers.push({id, type: 'line', source: 'overlay-' + overlay.id,
            'source-layer': overlay.layer, layout: {visibility: overlay.id === element.dataset.selectedOverlay ? 'visible' : 'none'},
            paint: {'line-color': overlay.role === 'contours' ? '#98683d' : '#ab3050',
                'line-width': overlay.role === 'contours' ? 1 : 2}});
    }
    const map = new maplibregl.Map({container: element, style, center: [header.centerLon, header.centerLat], zoom: header.centerZoom, maxZoom: 20, attributionControl: true});
    map.addControl(new maplibregl.NavigationControl(), 'top-right');
    map.addControl(new maplibregl.ScaleControl());
    // Browser/device location is opt-in; no location is sent to Axiom
    // or an external geolocation service by the map reader.
    if (window.isSecureContext && navigator.geolocation) {
        map.addControl(new maplibregl.GeolocateControl({
            positionOptions: {enableHighAccuracy: true},
            fitBoundsOptions: {maxZoom: 16},
            trackUserLocation: true,
            showAccuracyCircle: true,
            showUserLocation: true
        }), 'top-right');
    }
    map.on('error', fail);
    map.once('load', () => {
        const controls = document.getElementById('map-overlay-controls');
        for (const overlay of overlays) {
            const button = document.createElement('button');
            button.type = 'button';
            button.textContent = overlay.title;
            button.setAttribute('aria-pressed', String(overlay.id === element.dataset.selectedOverlay));
            button.addEventListener('click', () => {
                const enabled = button.getAttribute('aria-pressed') !== 'true';
                map.setLayoutProperty('overlay-' + overlay.id + '-line', 'visibility', enabled ? 'visible' : 'none');
                button.setAttribute('aria-pressed', String(enabled));
            });
            controls.append(button);
        }
        toggle.disabled = false;
        toggle.addEventListener('click', () => {
            const enabled = toggle.getAttribute('aria-pressed') !== 'true';
            for (const id of trailLayers) map.setLayoutProperty(id, 'visibility', enabled ? 'visible' : 'none');
            toggle.setAttribute('aria-pressed', String(enabled));
            legend.hidden = !enabled;
        });
    });
    map.once('idle', () => { element.dataset.ready = 'true'; });
} catch (error) { fail(); }
