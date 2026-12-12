/*
 * AllSpeak locate plugin — read the browser's current position.
 *
 *     locate me giving Latitude and Longitude
 *         on failure ...
 *
 * The two targets are plain variables; the command writes the latitude and
 * longitude there as text, so they can go straight into input fields. A denied
 * permission, no fix, or a browser without geolocation reaches the failure
 * clause with `the error`.
 */
const AllSpeak_Locate = {

	name: `AllSpeak_Locate`,

	getHandler: token => {
		const word = AllSpeak_Language.reverseWord(token);
		if (word === `locate`) return AllSpeak_Locate.Locate;
		if (word === `paste`) return AllSpeak_Locate.Paste;
		return null;
	},

	Locate: {

		compile: compiler => {
			const lino = compiler.getLino();
			if (!compiler.nextIsWord(`me`)) {
				return false;
			}
			if (!compiler.nextIsWord(`giving`)) {
				throw new Error(`Expected 'giving' after 'locate me'`);
			}
			compiler.next();
			if (!compiler.isSymbol()) {
				throw new Error(`Expected a variable for latitude`);
			}
			const lat = compiler.getSymbolRecord();
			if (lat.keyword !== `variable`) {
				throw new Error(`'${lat.name}' is not a variable`);
			}
			if (!compiler.nextIsWord(`and`)) {
				throw new Error(`Expected 'and' before the longitude variable`);
			}
			compiler.next();
			if (!compiler.isSymbol()) {
				throw new Error(`Expected a variable for longitude`);
			}
			const lng = compiler.getSymbolRecord();
			if (lng.keyword !== `variable`) {
				throw new Error(`'${lng.name}' is not a variable`);
			}
			compiler.next();
			const pc = compiler.getPc();
			compiler.addCommand({
				domain: `locate`,
				keyword: `locate`,
				lino,
				lat: lat.name,
				lng: lng.name,
				onError: null
			});
			if (compiler.consumeFailureClause()) {
				compiler.getCommandAt(pc).onError = compiler.getPc() + 1;
				compiler.completeHandler();
			}
			return true;
		},

		run: program => {
			const command = program[program.pc];
			if (command.isSymbol) {
				return command.pc + 1;
			}
			const scriptId = program.script;
			const pc = program.pc;
			if (typeof navigator === `undefined` || !navigator.geolocation) {
				return locateFail(scriptId, pc,
					new Error(`This browser has no location service`));
			}
			navigator.geolocation.getCurrentPosition(
				position => locateContinue(
					scriptId, pc,
					position.coords.latitude,
					position.coords.longitude
				),
				error => locateFail(scriptId, pc,
					new Error(error && error.message ? error.message : `location unavailable`)),
				{ enableHighAccuracy: true, timeout: 10000, maximumAge: 0 }
			);
			return 0;
		}
	},

	Paste: {

		compile: compiler => {
			const lino = compiler.getLino();
			if (!compiler.nextIsWord(`location`)) {
				return false;
			}
			if (!compiler.nextIsWord(`giving`)) {
				throw new Error(`Expected 'giving' after 'paste location'`);
			}
			compiler.next();
			if (!compiler.isSymbol()) {
				throw new Error(`Expected a variable for latitude`);
			}
			const lat = compiler.getSymbolRecord();
			if (lat.keyword !== `variable`) {
				throw new Error(`'${lat.name}' is not a variable`);
			}
			if (!compiler.nextIsWord(`and`)) {
				throw new Error(`Expected 'and' before the longitude variable`);
			}
			compiler.next();
			if (!compiler.isSymbol()) {
				throw new Error(`Expected a variable for longitude`);
			}
			const lng = compiler.getSymbolRecord();
			if (lng.keyword !== `variable`) {
				throw new Error(`'${lng.name}' is not a variable`);
			}
			compiler.next();
			const pc = compiler.getPc();
			compiler.addCommand({
				domain: `locate`,
				keyword: `paste`,
				lino,
				lat: lat.name,
				lng: lng.name,
				onError: null
			});
			if (compiler.consumeFailureClause()) {
				compiler.getCommandAt(pc).onError = compiler.getPc() + 1;
				compiler.completeHandler();
			}
			return true;
		},

		run: program => {
			const command = program[program.pc];
			if (command.isSymbol) {
				return command.pc + 1;
			}
			const scriptId = program.script;
			const pc = program.pc;
			if (typeof navigator === `undefined` || !navigator.clipboard ||
					!navigator.clipboard.readText) {
				return locateFail(scriptId, pc,
					new Error(`This browser cannot read the clipboard`));
			}
			navigator.clipboard.readText().then(
				text => pasteContinue(scriptId, pc, text),
				error => locateFail(scriptId, pc,
					new Error(error && error.message ? error.message : `clipboard unavailable`))
			);
			return 0;
		}
	},

	// The runtime calls the domain's own `run`; pick the command's handler.
	run: program => {
		const command = program[program.pc];
		return command.keyword === `paste`
			? AllSpeak_Locate.Paste.run(program)
			: AllSpeak_Locate.Locate.run(program);
	},

	value: {
		compile: () => null,
		get: () => null
	},

	condition: {
		compile: () => {},
		test: () => {}
	}
};

function locateContinue(scriptId, pc, lat, lng) {
	assignPosition(scriptId, pc, lat.toFixed(6), lng.toFixed(6));
}

function pasteContinue(scriptId, pc, text) {
	const p = AllSpeak.scripts[scriptId];
	if (!p) return;
	const c = p[pc];
	if (!c) return;
	const parts = String(text || ``).trim().split(/[\s,]+/).filter(Boolean);
	if (parts.length < 2) {
		locateFail(scriptId, pc,
			new Error(`The clipboard does not contain "latitude, longitude"`));
		return;
	}
	const lat = Number(parts[0]);
	const lng = Number(parts[1]);
	if (!Number.isFinite(lat) || !Number.isFinite(lng)) {
		locateFail(scriptId, pc,
			new Error(`The clipboard does not contain "latitude, longitude"`));
		return;
	}
	assignPosition(scriptId, pc, lat.toFixed(6), lng.toFixed(6));
}

function assignPosition(scriptId, pc, latText, lngText) {
	const p = AllSpeak.scripts[scriptId];
	if (!p) return;
	const c = p[pc];
	if (!c) return;
	const latRecord = p.getSymbolRecord(c.lat);
	const lngRecord = p.getSymbolRecord(c.lng);
	const latIndex = latRecord.index;
	const lngIndex = lngRecord.index;
	latRecord.value[latIndex] = {
		type: `constant`,
		numeric: false,
		content: latText
	};
	lngRecord.value[lngIndex] = {
		type: `constant`,
		numeric: false,
		content: lngText
	};
	latRecord.used = true;
	lngRecord.used = true;
	p.run(c.pc + 1);
}

function locateFail(scriptId, pc, error) {
	const p = AllSpeak.scripts[scriptId];
	if (!p) return;
	const command = p[pc];
	if (!command) return;
	const message = (error && (error.message || String(error))) || `unknown error`;
	if (command.onError) {
		p.errorMessage = message;
		p.run(command.onError);
	} else {
		p.runtimeError(command.lino, message);
	}
	return 0;
}

// eslint-disable-next-line no-unused-vars
AllSpeak.domain.locate = AllSpeak_Locate;
