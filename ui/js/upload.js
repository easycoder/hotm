/*
 * AllSpeak upload plugin — send a chosen photograph to the Here On The Map API.
 *
 *     upload file PhotoInput to Api cat `/media` giving PhotoUrl
 *         on failure ...
 *
 * The picture is resized to 1600 pixels on its longest edge and re-encoded
 * before it leaves the browser. Re-encoding is what strips EXIF and GPS, and
 * resizing means a phone's twelve-megapixel original does not travel over a
 * mobile connection. The server only ever sees a clean JPEG, PNG or WebP.
 *
 * The command is fail-capable: a cancelled picker, an image the browser cannot
 * decode, or a refused upload all reach the script's failure clause.
 */
const AllSpeak_Upload = {

	name: `AllSpeak_Upload`,

	MAX_EDGE: 1600,

	getHandler: token => {
		return AllSpeak_Language.reverseWord(token) === `upload`
			? AllSpeak_Upload.Upload
			: null;
	},

	Upload: {

		compile: compiler => {
			const lino = compiler.getLino();
			const kind = AllSpeak_Language.reverseWord(compiler.nextToken());
			if (kind !== `file` && kind !== `image`) {
				throw new Error(`Expected 'file' after 'upload'`);
			}
			compiler.next();
			if (!compiler.isSymbol()) {
				throw new Error(`Expected a file input after 'upload file'`);
			}
			const input = compiler.getSymbolRecord();
			if (input.keyword !== `file` && input.keyword !== `input`) {
				throw new Error(`'${input.name}' is not a file input`);
			}
			compiler.next();
			if (!compiler.isWord(`to`)) {
				throw new Error(`Expected 'to' and the API address`);
			}
			compiler.next();
			const url = compiler.getValue();
			if (!compiler.isWord(`giving`) && !compiler.isWord(`into`)) {
				throw new Error(`Expected 'giving' and the variable for the image URL`);
			}
			compiler.next();
			if (!compiler.isSymbol()) {
				throw new Error(`Expected a variable for the image URL`);
			}
			const target = compiler.getSymbolRecord();
			if (target.keyword !== `variable`) {
				throw new Error(`'${target.name}' is not a variable`);
			}
			compiler.next();
			const pc = compiler.getPc();
			compiler.addCommand({
				domain: `upload`,
				keyword: `upload`,
				lino,
				input: input.name,
				url,
				target: target.name,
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
			const record = program.getSymbolRecord(command.input);
			const element = record && record.element ? record.element[record.index] : null;
			const files = element && element.files;
			if (!files || !files.length) {
				return uploadFail(program, command,
					new Error(`the file input '${command.input}' has no file chosen`));
			}
			const file = files[0];
			// Clearing the input lets the same picture be chosen again after a
			// failure; it does not affect the File object already taken.
			element.value = ``;
			const url = program.getValue(command.url);
			const target = program.getSymbolRecord(command.target);
			const targetIndex = target.index;
			return uploadAsync(program, command,
				() => uploadPicture(file, url),
				(p, c, result) => {
					target.value[targetIndex] = {
						type: `constant`,
						numeric: false,
						content: result.url
					};
					target.used = true;
				});
		}
	},

	// The runtime calls the domain's own `run`, which dispatches to the one
	// command this vocabulary defines.
	run: program => AllSpeak_Upload.Upload.run(program),

	value: {
		compile: () => null,
		get: () => null
	},

	condition: {
		compile: () => {},
		test: () => {}
	}
};

// ---------------------------------------------------------------------------------------------
// The platform half: decode, shrink, re-encode, POST.
// ---------------------------------------------------------------------------------------------

async function uploadDecode(file) {
	if (window.createImageBitmap) {
		try {
			return await createImageBitmap(file, { imageOrientation: `from-image` });
		} catch (error) {
			// Fall through to the <img> path, which handles formats or
			// browsers that createImageBitmap refuses.
		}
	}
	return new Promise((resolve, reject) => {
		const url = URL.createObjectURL(file);
		const image = new Image();
		image.onload = () => {
			URL.revokeObjectURL(url);
			resolve(image);
		};
		image.onerror = () => {
			URL.revokeObjectURL(url);
			reject(new Error(`The picture could not be decoded`));
		};
		image.src = url;
	});
}

async function uploadPicture(file, url) {
	const source = await uploadDecode(file);
	const sourceWidth = source.width || source.naturalWidth;
	const sourceHeight = source.height || source.naturalHeight;
	if (!sourceWidth || !sourceHeight) {
		throw new Error(`The picture has no size`);
	}
	const scale = Math.min(1, AllSpeak_Upload.MAX_EDGE / Math.max(sourceWidth, sourceHeight));
	const width = Math.max(1, Math.round(sourceWidth * scale));
	const height = Math.max(1, Math.round(sourceHeight * scale));
	const canvas = document.createElement(`canvas`);
	canvas.width = width;
	canvas.height = height;
	const context = canvas.getContext(`2d`);
	if (!context) {
		throw new Error(`The browser could not prepare the picture`);
	}
	const keepAlpha = file.type === `image/png`;
	if (!keepAlpha) {
		context.fillStyle = `#ffffff`;
		context.fillRect(0, 0, width, height);
	}
	context.drawImage(source, 0, 0, width, height);
	if (source.close) {
		source.close();
	}
	const type = file.type === `image/png`
		? `image/png`
		: file.type === `image/webp`
			? `image/webp`
			: `image/jpeg`;
	const extension = type === `image/png` ? `png` : type === `image/webp` ? `webp` : `jpg`;
	const blob = await new Promise((resolve, reject) => {
		canvas.toBlob(result => {
			if (result) {
				resolve(result);
			} else {
				reject(new Error(`The picture could not be encoded`));
			}
		}, type, 0.85);
	});

	const form = new FormData();
	form.append(`file`, blob, `photo.${extension}`);
	form.append(`width`, `${width}`);
	form.append(`height`, `${height}`);
	const response = await fetch(url, {
		method: `POST`,
		body: form,
		credentials: `include`
	});
	if (!response.ok) {
		const text = await response.text();
		let detail = text;
		try {
			detail = JSON.parse(text).detail || text;
		} catch (error) {
			// Not JSON; the body itself is the explanation.
		}
		throw new Error(`The upload failed (${response.status})${detail ? `: ${detail}` : ``}`);
	}
	const answer = await response.json();
	if (!answer.url) {
		throw new Error(`The server did not return an image address`);
	}
	return { url: answer.url, width, height };
}

// ---------------------------------------------------------------------------------------------
// Async delivery, modelled on the bundled photo plugin.
// ---------------------------------------------------------------------------------------------

function uploadAsync(program, command, perform, assign) {
	const scriptId = program.script;
	const pc = program.pc;
	const answer = (ok, payload) => {
		const p = AllSpeak.scripts[scriptId];
		if (!p) {
			return;
		}
		const c = p[pc];
		if (!c) {
			return;
		}
		if (ok) {
			try {
				if (assign) {
					assign(p, c, payload);
				}
			} catch (error) {
				answer(false, error);
				return;
			}
			p.run(c.pc + 1);
			return;
		}
		const message = (payload && (payload.message || String(payload))) || `unknown error`;
		if (c.onError) {
			p.errorMessage = message;
			p.run(c.onError);
		} else {
			p.runtimeError(c.lino, message);
		}
	};
	try {
		perform(program, command).then(
			result => answer(true, result),
			error => answer(false, error)
		);
	} catch (error) {
		answer(false, error);
	}
	return 0;
}

function uploadFail(program, command, error) {
	const message = (error && (error.message || String(error))) || `unknown error`;
	if (command.onError) {
		program.errorMessage = message;
		program.run(command.onError);
	} else {
		program.runtimeError(command.lino, message);
	}
	return 0;
}

// eslint-disable-next-line no-unused-vars
AllSpeak.domain.upload = AllSpeak_Upload;
