/*
 * AllSpeak OSM plugin — a Leaflet map domain for Here On The Map.
 *
 * The vocabulary deliberately mirrors the bundled `gmap` plugin so the
 * 2019 scripts read the same after the map provider changes:
 *
 *     osm Map
 *     marker Marker
 *     create Map in MapDiv
 *     create Marker in Map
 *     set the position of Marker to Position
 *     on click Map / on move Map / on zoom Map / on click Marker
 *     on click label Marker            (a tap on a marker's title label)
 *     the edges of Map / the zoom of Map / the title of Marker
 *     mark my location on Map
 *
 * Leaflet and its CSS must be on the page before this file. The plugin does
 * not fetch them: a public site should serve its own copy, not depend on a
 * CDN at run time.
 */
const AllSpeak_OSM = {

	name: `AllSpeak_OSM`,

	// The standard OpenStreetMap tile layer stops at zoom 19. Keeping the
	// limit here prevents a caller setting a higher map level and leaving the
	// reader on a blank map.
	MAX_ZOOM: 19,

	tiles: {
		roadmap: `https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png`,
		satellite: `https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}`
	},

	attribution: {
		roadmap: `&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors`,
		satellite: `Tiles &copy; Esri &mdash; Source: Esri, Maxar, Earthstar Geographics`
	},

	escapeHtml: value => String(value)
		.replace(/&/g, `&amp;`)
		.replace(/</g, `&lt;`)
		.replace(/>/g, `&gt;`)
		.replace(/"/g, `&quot;`),

	levelColor: (level, tone) => {
		// Two ramps: green for the reader's own pins, yellow for everyone
		// else's. Both run from pale at zoom 2 to dark at zoom 19.
		const value = Math.max(2, Math.min(19, parseFloat(level) || 2));
		const t = (value - 2) / 17;
		if (tone === `mine`) {
			return `hsl(135, ${(45 + 20 * t).toFixed(1)}%, ${(86 - 61 * t).toFixed(1)}%)`;
		}
		return `hsl(${(50 - 5 * t).toFixed(1)}, 95%, ${(85 - 50 * t).toFixed(1)}%)`;
	},

	pinIcon: (color, outline) => L.divIcon({
		className: `hotm-pin`,
		html: `<svg width="26" height="38" viewBox="0 0 26 38" xmlns="http://www.w3.org/2000/svg">
			<path d="M13 0C5.8 0 0 5.8 0 13c0 9.8 13 25 13 25s13-15.2 13-25C26 5.8 20.2 0 13 0z"
				fill="${color || `#ffdd00`}" stroke="${outline || `#1b1b1b`}" stroke-width="1.6"/>
			<circle cx="13" cy="13" r="4.2" fill="#1b1b1b" opacity="0.45"/>
		</svg>`,
		iconSize: [26, 38],
		iconAnchor: [13, 38],
		tooltipAnchor: [0, -30]
	}),

	clusterPx: () => (
		window.matchMedia && window.matchMedia(`(pointer: coarse)`).matches ? 44 : 32
	),

	clusterIcon: count => L.divIcon({
		className: `hotm-pin hotm-cluster`,
		html: `<svg width="26" height="38" viewBox="0 0 26 38" xmlns="http://www.w3.org/2000/svg">
			<path d="M13 0C5.8 0 0 5.8 0 13c0 9.8 13 25 13 25s13-15.2 13-25C26 5.8 20.2 0 13 0z"
				fill="#e83e8c" stroke="#1b1b1b" stroke-width="1.8"/>
			<text x="13" y="18" text-anchor="middle" fill="#fff" font-size="11"
				font-family="system-ui, sans-serif" font-weight="700">${count}</text>
		</svg>`,
		iconSize: [26, 38],
		iconAnchor: [13, 38],
		tooltipAnchor: [0, -30]
	}),

	clusterMarkers: (mapRecord, program) => {
		if (!mapRecord.map) {
			return;
		}
		(mapRecord.clusterMarkers || []).forEach(marker => mapRecord.map.removeLayer(marker));
		mapRecord.clusterMarkers = [];
		mapRecord.clusters = [];
		const markers = (mapRecord.markers || []).filter(
			marker => !marker._hotmCluster && marker._hotmColor !== `#ff7a00`
		);
		const threshold = AllSpeak_OSM.clusterPx();
		const points = markers.map(marker =>
			mapRecord.map.latLngToContainerPoint(marker.getLatLng())
		);
		const used = new Set();
		for (let i = 0; i < markers.length; i += 1) {
			if (used.has(i)) {
				continue;
			}
			const group = [markers[i]];
			used.add(i);
			for (let j = i + 1; j < markers.length; j += 1) {
				if (!used.has(j) && points[i].distanceTo(points[j]) < threshold) {
					group.push(markers[j]);
					used.add(j);
				}
			}
			if (group.length < 2) {
				continue;
			}
			const lat = group.reduce((sum, marker) => sum + marker.getLatLng().lat, 0) / group.length;
			const lng = group.reduce((sum, marker) => sum + marker.getLatLng().lng, 0) / group.length;
			const clusterLabel = `${group.length} pins here`;
			const cluster = L.marker([lat, lng], {
				icon: AllSpeak_OSM.clusterIcon(group.length),
				title: clusterLabel,
				alt: clusterLabel
			});
			cluster._hotmCluster = true;
			cluster.on(`click`, function () {
				const index = mapRecord.clusters.findIndex(item => item.marker === cluster);
				mapRecord.selectedCluster = index;
				if (mapRecord.onClusterClick) {
					program.run(mapRecord.onClusterClick);
				}
			});
			group.forEach(marker => mapRecord.map.removeLayer(marker));
			cluster.addTo(mapRecord.map);
			mapRecord.clusterMarkers.push(cluster);
			mapRecord.clusters.push({ marker: cluster, members: group });
		}
	},

	applyTiles: mapRecord => {
		if (!mapRecord.map) {
			return;
		}
		if (mapRecord.tileLayer) {
			mapRecord.map.removeLayer(mapRecord.tileLayer);
		}
		const type = mapRecord.type || `roadmap`;
		const url = mapRecord.tiles || AllSpeak_OSM.tiles[type] || AllSpeak_OSM.tiles.roadmap;
		const attribution = mapRecord.attribution || AllSpeak_OSM.attribution[type] ||
			AllSpeak_OSM.attribution.roadmap;
		mapRecord.tileLayer = L.tileLayer(url, {
			attribution,
			minZoom: mapRecord.minzoom || 2,
			maxZoom: Math.min(
				parseInt(mapRecord.maxzoom, 10) || AllSpeak_OSM.MAX_ZOOM,
				AllSpeak_OSM.MAX_ZOOM
			)
		}).addTo(mapRecord.map);
	},

	setupMap: (parentElement, mapRecord, program) => {
		if (mapRecord.map) {
			mapRecord.map.invalidateSize();
			mapRecord.map.setView(
				[parseFloat(mapRecord.latitude), parseFloat(mapRecord.longitude)],
				parseFloat(mapRecord.zoom)
			);
			return;
		}

		const element = document.createElement(`div`);
		element.style.width = `100%`;
		element.style.height = `100%`;
		parentElement.appendChild(element);

		const map = L.map(element, {
			zoomControl: true,
			minZoom: mapRecord.minzoom || 2,
			maxZoom: Math.min(
				parseInt(mapRecord.maxzoom, 10) || AllSpeak_OSM.MAX_ZOOM,
				AllSpeak_OSM.MAX_ZOOM
			),
			worldCopyJump: true,
			// Fractional levels: the wheel settles on multiples of a tenth
			// instead of jumping a whole level per notch, and a wheel notch
			// moves about half a level rather than one.
			zoomSnap: 0.1,
			wheelPxPerZoomLevel: 180
		});
		mapRecord.map = map;
		mapRecord.program = program;
		mapRecord.markers = [];
		mapRecord.clusterMarkers = [];
		mapRecord.clusters = [];
		map.setView(
			[parseFloat(mapRecord.latitude), parseFloat(mapRecord.longitude)],
			parseFloat(mapRecord.zoom)
		);
		AllSpeak_OSM.applyTiles(mapRecord);

		map.on(`moveend`, function () {
			if (mapRecord.onMove) {
				program.run(mapRecord.onMove);
			}
		});
		map.on(`zoomend`, function () {
			if (mapRecord.onZoom) {
				program.run(mapRecord.onZoom);
			}
		});
		map.on(`click`, function (event) {
			mapRecord.clickPosition = {
				latitude: event.latlng.lat.toString(),
				longitude: event.latlng.lng.toString()
			};
			if (mapRecord.onClick) {
				program.run(mapRecord.onClick);
			}
		});
		window.addEventListener(`resize`, function () {
			map.invalidateSize();
		});
	},

	Create: {

		compile: compiler => {
			const lino = compiler.getLino();
			if (!compiler.nextIsSymbol()) {
				return false;
			}
			const symbolRecord = compiler.getSymbolRecord();
			const type = symbolRecord.keyword;
			if (type === `osm`) {
				if (compiler.nextIsWord(`in`) && compiler.nextIsSymbol()) {
					const parentRecord = compiler.getSymbolRecord();
					if (parentRecord.keyword === `div`) {
						compiler.next();
						compiler.addCommand({
							domain: `osm`, keyword: `create`, type, lino,
							name: symbolRecord.name, parent: parentRecord.name
						});
						return true;
					}
				}
				return false;
			}
			if (type === `marker`) {
				if (compiler.nextIsWord(`in`) && compiler.nextIsSymbol()) {
					const parentRecord = compiler.getSymbolRecord();
					if (parentRecord.keyword === `osm`) {
						compiler.next();
						compiler.addCommand({
							domain: `osm`, keyword: `create`, type, lino,
							name: symbolRecord.name, map: parentRecord.name
						});
						return true;
					}
				}
			}
			return false;
		},

		run: program => {
			const command = program[program.pc];
			const symbolRecord = program.getSymbolRecord(command.name);
			if (command.type === `osm`) {
				symbolRecord.parent = program.getSymbolRecord(command.parent);
				symbolRecord.markers = [];
				return command.pc + 1;
			}
			const mapRecord = program.getSymbolRecord(command.map);
			if (!mapRecord.map) {
				program.runtimeError(command.lino,
					`Create the map before creating markers in it.`);
				return 0;
			}
			const center = mapRecord.map.getCenter();
			const marker = L.marker([center.lat, center.lng], {
				icon: AllSpeak_OSM.pinIcon(symbolRecord.color || `#ffdd00`)
			}).addTo(mapRecord.map);
			marker._hotmIndex = symbolRecord.index;
			marker._hotmRecord = symbolRecord;
			symbolRecord.element[symbolRecord.index] = marker;
			mapRecord.markers.push(marker);
			marker.on(`click`, function () {
				if (!symbolRecord.onClick) {
					return;
				}
				symbolRecord.index = marker._hotmIndex;
				setTimeout(function () {
					AllSpeak.timestamp = Date.now();
					program.run(symbolRecord.onClick);
				}, 1);
			});
			return command.pc + 1;
		}
	},

	Mark: {
		compile: compiler => {
			const lino = compiler.getLino();
			if (!compiler.nextIsWord(`my`)) {
				return false;
			}
			if (!compiler.nextIsWord(`location`)) {
				return false;
			}
			if (!compiler.nextIsWord(`on`)) {
				return false;
			}
			if (!compiler.nextIsSymbol()) {
				return false;
			}
			const symbolRecord = compiler.getSymbolRecord();
			if (symbolRecord.keyword !== `osm`) {
				return false;
			}
			compiler.next();
			compiler.addCommand({
				domain: `osm`, keyword: `mark`, lino, name: symbolRecord.name
			});
			return true;
		},

		run: program => {
			const command = program[program.pc];
			const mapRecord = program.getSymbolRecord(command.name);
			if (typeof navigator === `undefined` || !navigator.geolocation || !mapRecord.map) {
				return command.pc + 1;
			}
			navigator.geolocation.getCurrentPosition(
				position => {
					const lat = position.coords.latitude;
					const lng = position.coords.longitude;
					if (mapRecord.locationMarker) {
						mapRecord.locationMarker.setLatLng([lat, lng]);
						return;
					}
					const marker = L.marker([lat, lng], {
						icon: AllSpeak_OSM.pinIcon(`#1d6fd8`),
						interactive: false
					}).addTo(mapRecord.map);
					const element = marker.getElement();
					if (element) {
						element.classList.add(`hotm-location`);
					}
					mapRecord.locationMarker = marker;
				},
				() => {
					// No permission or no fix: there is simply no pin.
				},
				{ enableHighAccuracy: false, timeout: 10000, maximumAge: 60000 }
			);
			return command.pc + 1;
		}
	},

	OSM: {
		compile: compiler => {
			compiler.compileVariable(`osm`, `osm`);
			return true;
		},
		run: program => program[program.pc].pc + 1
	},

	Marker: {
		compile: compiler => {
			compiler.compileVariable(`osm`, `marker`);
			return true;
		},
		run: program => program[program.pc].pc + 1
	},

	On: {
		compile: compiler => {
			const lino = compiler.getLino();
			const action = AllSpeak_Language.reverseWord(compiler.nextToken());
			if (action === `click` && compiler.peek() === `cluster`) {
				compiler.next();
				if (compiler.nextIsSymbol()) {
					const symbolRecord = compiler.getSymbolRecord();
					if (symbolRecord.keyword === `osm`) {
						compiler.next();
						compiler.addCommand({
							domain: `osm`, keyword: `on`, lino, action: `cluster`,
							name: symbolRecord.name
						});
						return compiler.completeHandler();
					}
				}
				return false;
			}
			if (action === `click` && compiler.peek() === `label`) {
				compiler.next();
				if (compiler.nextIsSymbol()) {
					const symbolRecord = compiler.getSymbolRecord();
					if (symbolRecord.keyword === `marker`) {
						compiler.next();
						compiler.addCommand({
							domain: `osm`, keyword: `on`, lino, action: `labelclick`,
							name: symbolRecord.name
						});
						return compiler.completeHandler();
					}
				}
				return false;
			}
			if ([`click`, `move`, `zoom`, `type`].includes(action)) {
				if (compiler.nextIsSymbol()) {
					const symbolRecord = compiler.getSymbolRecord();
					if (symbolRecord.keyword === `osm` ||
						(symbolRecord.keyword === `marker` && action === `click`)) {
						compiler.next();
						compiler.addCommand({
							domain: `osm`, keyword: `on`, lino, action,
							name: symbolRecord.name
						});
						return compiler.completeHandler();
					}
				}
			}
			return false;
		},

		run: program => {
			const command = program[program.pc];
			const symbolRecord = program.getSymbolRecord(command.name);
			switch (command.action) {
			case `click`:
				if (symbolRecord.keyword === `marker`) {
					symbolRecord.onClick = command.pc + 2;
				} else {
					symbolRecord.onClick = command.pc + 2;
				}
				break;
			case `move`:
				symbolRecord.onMove = command.pc + 2;
				break;
			case `zoom`:
				symbolRecord.onZoom = command.pc + 2;
				break;
			case `type`:
				symbolRecord.onType = command.pc + 2;
				break;
			case `labelclick`:
				symbolRecord.onLabelClick = command.pc + 2;
				break;
			case `cluster`:
				symbolRecord.onClusterClick = command.pc + 2;
				break;
			default:
				program.runtimeError(command.lino, `Unknown action '${command.action}'`);
				return 0;
			}
			return command.pc + 1;
		}
	},

	Cluster: {
		compile: compiler => {
			const lino = compiler.getLino();
			if (!compiler.nextIsWord(`markers`)) {
				return false;
			}
			if (!compiler.nextIsWord(`on`)) {
				return false;
			}
			if (!compiler.nextIsSymbol()) {
				return false;
			}
			const symbolRecord = compiler.getSymbolRecord();
			if (symbolRecord.keyword !== `osm`) {
				return false;
			}
			compiler.next();
			compiler.addCommand({
				domain: `osm`, keyword: `cluster`, lino, name: symbolRecord.name
			});
			return true;
		},
		run: program => {
			const command = program[program.pc];
			const mapRecord = program.getSymbolRecord(command.name);
			AllSpeak_OSM.clusterMarkers(mapRecord, program);
			return command.pc + 1;
		}
	},

	Remove: {
		compile: compiler => {
			const lino = compiler.getLino();
			if (!compiler.nextIsWord(`markers`)) {
				return false;
			}
			if (!compiler.nextIsWord(`from`)) {
				return false;
			}
			if (!compiler.nextIsSymbol()) {
				return false;
			}
			const symbolRecord = compiler.getSymbolRecord();
			if (symbolRecord.keyword !== `osm`) {
				return false;
			}
			compiler.next();
			compiler.addCommand({
				domain: `osm`, keyword: `remove`, lino, name: symbolRecord.name
			});
			return true;
		},
		run: program => {
			const command = program[program.pc];
			const mapRecord = program.getSymbolRecord(command.name);
			if (mapRecord.map) {
				(mapRecord.markers || []).forEach(marker => mapRecord.map.removeLayer(marker));
				(mapRecord.clusterMarkers || []).forEach(marker => mapRecord.map.removeLayer(marker));
				mapRecord.markers = [];
				mapRecord.clusterMarkers = [];
				mapRecord.clusters = [];
				mapRecord.selectedCluster = -1;
			}
			return command.pc + 1;
		}
	},

	Set: {
		compile: compiler => {
			const lino = compiler.getLino();
			compiler.skipWord(`the`);
			const attribute = AllSpeak_Language.reverseWord(compiler.getToken());
			const mapAttributes = [`key`, `latitude`, `longitude`, `zoom`, `type`, `tiles`,
				`attribution`, `minzoom`, `maxzoom`];
			const markerAttributes = [`label`, `title`, `position`, `color`, `level`, `tone`, `outline`, `id`];
			if (mapAttributes.includes(attribute) || markerAttributes.includes(attribute)) {
				if (compiler.nextIsWord(`of`) && compiler.nextIsSymbol()) {
					const symbolRecord = compiler.getSymbolRecord();
					const wanted = mapAttributes.includes(attribute) ? `osm` : `marker`;
					if (symbolRecord.keyword === wanted && compiler.nextIsWord(`to`)) {
						const value = compiler.getNextValue();
						compiler.addCommand({
							domain: `osm`, keyword: `set`, lino,
							name: symbolRecord.name, attribute, value
						});
						return true;
					}
				}
			}
			return false;
		},

		run: program => {
			const command = program[program.pc];
			const symbolRecord = program.getSymbolRecord(command.name);
			const value = program.getValue(command.value);
			const attribute = command.attribute;
			if (symbolRecord.keyword === `osm`) {
				if ([`latitude`, `longitude`, `zoom`, `type`, `tiles`, `attribution`,
					`minzoom`, `maxzoom`].includes(attribute)) {
					symbolRecord[attribute] = value;
					if (symbolRecord.map) {
						if ([`type`, `tiles`, `attribution`, `minzoom`, `maxzoom`].includes(attribute)) {
							AllSpeak_OSM.applyTiles(symbolRecord);
						}
						if (attribute === `minzoom`) {
							symbolRecord.map.setMinZoom(parseInt(value, 10));
						}
						if (attribute === `maxzoom`) {
							const maxZoom = Math.min(
								parseInt(value, 10) || AllSpeak_OSM.MAX_ZOOM,
								AllSpeak_OSM.MAX_ZOOM
							);
							symbolRecord.maxzoom = maxZoom;
							symbolRecord.map.setMaxZoom(maxZoom);
						}
					}
				} else if (attribute === `key`) {
					// Accepted for source compatibility with gmap; Leaflet needs no key.
					symbolRecord.key = value;
				}
				return command.pc + 1;
			}

			const marker = symbolRecord.element[symbolRecord.index];
			if (!marker) {
				return command.pc + 1;
			}
			if (attribute === `position`) {
				const position = typeof value === `string` ? JSON.parse(value) : value;
				symbolRecord.latitude = position.latitude;
				symbolRecord.longitude = position.longitude;
				marker.setLatLng([parseFloat(position.latitude), parseFloat(position.longitude)]);
			} else if (attribute === `color`) {
				symbolRecord.color = value;
				marker._hotmColor = value;
				marker.setIcon(AllSpeak_OSM.pinIcon(value, symbolRecord.outline));
			} else if (attribute === `level`) {
				symbolRecord.level = value;
				marker._hotmLevel = value;
				marker.setIcon(AllSpeak_OSM.pinIcon(
					AllSpeak_OSM.levelColor(value, symbolRecord.tone),
					symbolRecord.outline
				));
			} else if (attribute === `tone`) {
				symbolRecord.tone = value;
				marker._hotmTone = value;
				marker.setIcon(AllSpeak_OSM.pinIcon(
					AllSpeak_OSM.levelColor(symbolRecord.level, value),
					symbolRecord.outline
				));
			} else if (attribute === `outline`) {
				symbolRecord.outline = value;
				marker.setIcon(AllSpeak_OSM.pinIcon(
					AllSpeak_OSM.levelColor(symbolRecord.level, symbolRecord.tone),
					value
				));
			} else if (attribute === `title`) {
				symbolRecord.title = value;
				marker.options.title = value;
				if (marker.getElement()) {
					marker.getElement().setAttribute(`title`, value);
				}
			} else if (attribute === `label`) {
				symbolRecord.label = value;
				marker.off(`tooltipopen`, marker._hotmLabelOpen);
				marker.unbindTooltip();
				if (value) {
					marker.bindTooltip(AllSpeak_OSM.escapeHtml(value), {
						permanent: true,
						interactive: true,
						direction: `top`,
						offset: [0, -40],
						className: `hotm-tap-label`
					});
					marker._hotmLabelOpen = function () {
						const element = marker.getTooltip() && marker.getTooltip().getElement();
						if (!element) {
							setTimeout(marker._hotmLabelOpen, 0);
							return;
						}
						if (element._hotmLabelClick) {
							return;
						}
						element._hotmLabelClick = function (event) {
							L.DomEvent.stopPropagation(event);
							if (symbolRecord.onLabelClick) {
								symbolRecord.index = marker._hotmIndex;
								program.run(symbolRecord.onLabelClick);
							}
						};
						L.DomEvent.on(element, `click`, element._hotmLabelClick);
					};
					marker.on(`tooltipopen`, marker._hotmLabelOpen);
					marker._hotmLabelOpen();
				}
			} else if (attribute === `id`) {
				symbolRecord.id = symbolRecord.id || [];
				symbolRecord.id[symbolRecord.index] = value;
				marker._hotmId = value;
			}
			return command.pc + 1;
		}
	},

	Show: {
		compile: compiler => {
			const lino = compiler.getLino();
			if (compiler.nextIsSymbol()) {
				const symbolRecord = compiler.getSymbolRecord();
				if (symbolRecord.keyword === `osm`) {
					compiler.next();
					compiler.addCommand({
						domain: `osm`, keyword: `show`, lino, name: symbolRecord.name
					});
					return true;
				}
			}
			return false;
		},

		run: program => {
			const command = program[program.pc];
			const mapRecord = program.getSymbolRecord(command.name);
			if (typeof L === `undefined`) {
				program.runtimeError(command.lino,
					`Leaflet is not loaded. Add leaflet.js before the AllSpeak runtime.`);
				return 0;
			}
			const parentElement = mapRecord.parent.element[mapRecord.parent.index];
			AllSpeak_OSM.setupMap(parentElement, mapRecord, program);
			mapRecord.map.invalidateSize();
			return command.pc + 1;
		}
	},

	Update: {
		compile: compiler => {
			const lino = compiler.getLino();
			if (compiler.nextIsSymbol()) {
				const symbolRecord = compiler.getSymbolRecord();
				if (symbolRecord.keyword === `osm`) {
					compiler.next();
					compiler.addCommand({
						domain: `osm`, keyword: `update`, lino, name: symbolRecord.name
					});
					return true;
				}
			}
			return false;
		},

		run: program => {
			const command = program[program.pc];
			const mapRecord = program.getSymbolRecord(command.name);
			if (mapRecord.map) {
				mapRecord.map.setView(
					[parseFloat(mapRecord.latitude), parseFloat(mapRecord.longitude)],
					parseFloat(mapRecord.zoom)
				);
			}
			return command.pc + 1;
		}
	},

	getHandler: name => {
		switch (AllSpeak_Language.reverseWord(name)) {
		case `create`:
			return AllSpeak_OSM.Create;
		case `osm`:
			return AllSpeak_OSM.OSM;
		case `marker`:
			return AllSpeak_OSM.Marker;
		case `on`:
			return AllSpeak_OSM.On;
		case `remove`:
			return AllSpeak_OSM.Remove;
		case `cluster`:
			return AllSpeak_OSM.Cluster;
		case `set`:
			return AllSpeak_OSM.Set;
		case `show`:
			return AllSpeak_OSM.Show;
		case `mark`:
			return AllSpeak_OSM.Mark;
		case `update`:
			return AllSpeak_OSM.Update;
		default:
			return null;
		}
	},

	run: program => {
		const command = program[program.pc];
		const handler = AllSpeak_OSM.getHandler(command.keyword);
		if (!handler) {
			program.runtimeError(command.lino,
				`Unknown keyword '${command.keyword}' in the 'osm' package`);
		}
		return handler.run(program);
	},

	value: {

		compile: compiler => {
			if (compiler.isWord(`the`)) {
				compiler.next();
			}
			const type = AllSpeak_Language.reverseWord(compiler.getToken());

			if (type === `click`) {
				if (compiler.nextIsWord(`position`) && compiler.nextIsWord(`of`) &&
					compiler.nextIsSymbol()) {
					const mapRecord = compiler.getSymbolRecord();
					if (mapRecord.keyword === `osm`) {
						compiler.next();
						return { domain: `osm`, type, name: mapRecord.name };
					}
				}
				return null;
			}

			if ([`north`, `south`, `east`, `west`].includes(type)) {
				if (compiler.nextIsWord(`edge`) && compiler.nextIsWord(`of`) &&
					compiler.nextIsSymbol()) {
					const mapRecord = compiler.getSymbolRecord();
					if (mapRecord.keyword === `osm`) {
						compiler.next();
						return { domain: `osm`, type: `edge`, edge: type, name: mapRecord.name };
					}
				}
				return null;
			}

			if (compiler.nextIsWord(`of`) && compiler.nextIsSymbol()) {
				const symbolRecord = compiler.getSymbolRecord();
				const mapTypes = [`latitude`, `longitude`, `type`, `zoom`, `bounds`, `edges`, `cluster`];
				const markerTypes = [`latitude`, `longitude`, `title`, `id`, `label`, `position`];
				if (symbolRecord.keyword === `osm` && mapTypes.includes(type) ||
					symbolRecord.keyword === `marker` && markerTypes.includes(type)) {
					compiler.next();
					return { domain: `osm`, type, name: symbolRecord.name };
				}
			}
			return null;
		},

		get: (program, value) => {
			const record = program.getSymbolRecord(value.name);
			const constant = content => ({ type: `constant`, numeric: false, content });

			if (value.type === `edge`) {
				const map = record.map;
				if (!map) {
					return constant(``);
				}
				const b = map.getBounds();
				const edge = {
					north: b.getNorth(),
					south: b.getSouth(),
					east: b.getEast(),
					west: b.getWest()
				}[value.edge];
				return constant(String(edge));
			}

			if (value.type === `click`) {
				return constant(JSON.stringify(record.clickPosition || {}));
			}
			if (value.type === `bounds` || value.type === `edges`) {
				if (!record.map) {
					return constant(`{}`);
				}
				const b = record.map.getBounds();
				return constant(JSON.stringify({
					north: b.getNorth(), south: b.getSouth(),
					east: b.getEast(), west: b.getWest()
				}));
			}
			if (value.type === `position`) {
				const marker = record.element[record.index];
				const latlng = marker.getLatLng();
				return constant(JSON.stringify({
					latitude: String(latlng.lat), longitude: String(latlng.lng)
				}));
			}
			if (value.type === `latitude`) {
				if (record.keyword === `osm`) {
					return constant(String(record.map.getCenter().lat));
				}
				return constant(String(record.element[record.index].getLatLng().lat));
			}
			if (value.type === `longitude`) {
				if (record.keyword === `osm`) {
					return constant(String(record.map.getCenter().lng));
				}
				return constant(String(record.element[record.index].getLatLng().lng));
			}
			if (value.type === `zoom`) {
				return constant(String(record.map.getZoom()));
			}
			if (value.type === `type`) {
				return constant(record.type || `roadmap`);
			}
			if (value.type === `cluster`) {
				const cluster = (record.clusters || [])[record.selectedCluster];
				if (!cluster) {
					return constant(`[]`);
				}
				const data = cluster.members.map(marker => ({
					id: marker._hotmId || ``,
					title: marker.options.title || ``,
					level: marker._hotmLevel || ``,
					mine: marker._hotmTone === `mine`
				}));
				data.sort((a, b) => {
					if (a.mine !== b.mine) {
						return a.mine ? -1 : 1;
					}
					return String(a.title).localeCompare(String(b.title));
				});
				return constant(JSON.stringify(data));
			}
			if (value.type === `title`) {
				const marker = record.element[record.index];
				return constant(marker.options.title || ``);
			}
			if (value.type === `label`) {
				const marker = record.element[record.index];
				const tooltip = marker.getTooltip();
				return constant(tooltip ? tooltip.getContent() : ``);
			}
			if (value.type === `id`) {
				return constant(record.id ? (record.id[record.index] || ``) : ``);
			}
			return constant(``);
		}
	},

	condition: {
		compile: () => {},
		test: () => {}
	}
};

// eslint-disable-next-line no-unused-vars
AllSpeak.domain.osm = AllSpeak_OSM;
