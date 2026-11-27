const dialog = document.querySelector("[data-photo-crop]");

if (typeof dialog?.showModal === "function" && window.createImageBitmap && window.FormDataEvent) {
	setupPhotoPicker();
}

function setupPhotoPicker() {
	const picker = document.querySelector("[data-profile-photo]");
	const input = picker.querySelector('input[type="file"]');
	const form = input.form;
	const choose = picker.querySelector("[data-choose-photo]");
	const edit = picker.querySelector("[data-edit-photo]");
	const remove = picker.querySelector("[data-remove-photo]");
	const preview = picker.querySelector("[data-photo-preview]");
	const placeholder = picker.querySelector("[data-photo-placeholder]");
	const pickerError = picker.querySelector("[data-photo-error]");
	const pickerStatus = picker.querySelector("[data-photo-status]");
	const cropError = dialog.querySelector("[data-crop-error]");
	const apply = dialog.querySelector("[data-crop-apply]");
	const canvas = dialog.querySelector("canvas");
	const context = canvas.getContext("2d");
	const zoom = dialog.querySelector("[data-crop-zoom]");
	const horizontal = dialog.querySelector("[data-crop-x]");
	const vertical = dialog.querySelector("[data-crop-y]");
	let selected;
	let editing;
	let loading = false;
	let drag;

	if (!context) {
		return;
	}

	function showError(element, message = "") {
		element.textContent = message;
		element.hidden = !message;
	}

	function updatePreview(message) {
		if (preview.getAttribute("src")) {
			URL.revokeObjectURL(preview.src);
		}
		if (selected) {
			preview.src = URL.createObjectURL(selected.file);
		}
		else {
			preview.removeAttribute("src");
		}
		preview.hidden = !selected;
		placeholder.hidden = Boolean(selected);
		edit.hidden = !selected;
		remove.hidden = !selected;
		choose.textContent = selected ? "Change photo" : "Choose photo";
		pickerStatus.textContent = message;
	}

	function cropBounds() {
		const side = Math.min(editing.width, editing.height) / zoom.valueAsNumber;
		return {side, xRange: editing.width - side, yRange: editing.height - side};
	}

	function drawCrop() {
		const {side, xRange, yRange} = cropBounds();
		context.clearRect(0, 0, canvas.width, canvas.height);
		context.drawImage(
			editing, xRange * horizontal.valueAsNumber / 100, yRange * vertical.valueAsNumber / 100, side, side,
			0, 0, canvas.width, canvas.height
		);
	}

	function openCrop(bitmap, position = [1, 50, 50]) {
		editing = bitmap;
		[zoom.value, horizontal.value, vertical.value] = position;
		showError(cropError);
		drawCrop();
		dialog.showModal();
	}

	input.hidden = true;
	picker.querySelector("[data-photo-actions]").hidden = false;
	choose.addEventListener("click", () => {
		if (!loading) {
			input.click();
		}
	});
	edit.addEventListener("click", () => {
		if (selected && !loading) {
			openCrop(selected.bitmap, selected.position);
		}
	});
	remove.addEventListener("click", () => {
		if (!loading) {
			selected.bitmap.close();
			selected = undefined;
			showError(pickerError);
			updatePreview("Profile photo removed.");
			choose.focus();
		}
	});

	input.addEventListener("change", async () => {
		const file = input.files[0];
		input.value = "";
		if (!file || loading) {
			return;
		}
		showError(pickerError);
		if (file.type && !["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
			showError(pickerError, "Choose a JPEG, PNG, or WebP image.");
			return;
		}
		if (file.size > 4 * 1024 * 1024) {
			showError(pickerError, "Your photo must be 4 MB or smaller.");
			return;
		}
		loading = true;
		pickerStatus.textContent = "Opening your photo.";
		try {
			const bitmap = await createImageBitmap(file);
			if (bitmap.width * bitmap.height > 24_000_000) {
				bitmap.close();
				showError(pickerError, "Choose an image smaller than 24 megapixels.");
				return;
			}
			openCrop(bitmap);
		}
		catch {
			showError(pickerError, "Choose a valid JPEG, PNG, or WebP image.");
		}
		finally {
			pickerStatus.textContent = "";
			loading = false;
		}
	});

	for (const control of [zoom, horizontal, vertical]) {
		control.addEventListener("input", drawCrop);
	}
	canvas.addEventListener("pointerdown", (event) => {
		if (event.isPrimary && event.button === 0) {
			drag = {x: event.clientX, y: event.clientY, horizontal: horizontal.valueAsNumber, vertical: vertical.valueAsNumber};
			canvas.setPointerCapture(event.pointerId);
		}
	});
	canvas.addEventListener("pointermove", (event) => {
		if (!drag || !canvas.hasPointerCapture(event.pointerId)) {
			return;
		}
		const {side, xRange, yRange} = cropBounds();
		const scale = side * 100 / canvas.clientWidth;
		if (xRange) {
			horizontal.value = drag.horizontal - (event.clientX - drag.x) * scale / xRange;
		}
		if (yRange) {
			vertical.value = drag.vertical - (event.clientY - drag.y) * scale / yRange;
		}
		drawCrop();
	});
	canvas.addEventListener("lostpointercapture", () => {
		drag = undefined;
	});

	dialog.querySelector("[data-crop-cancel]").addEventListener("click", () => dialog.close());
	dialog.addEventListener("close", () => {
		if (editing && editing !== selected?.bitmap) {
			editing.close();
		}
		editing = undefined;
		(selected ? edit : choose).focus();
	});
	apply.addEventListener("click", () => {
		apply.disabled = true;
		showError(cropError);
		const bitmap = editing;
		const position = [zoom.value, horizontal.value, vertical.value];
		canvas.toBlob((blob) => {
			apply.disabled = false;
			if (!dialog.open || editing !== bitmap) {
				return;
			}
			if (!blob) {
				showError(cropError, "The crop could not be saved. Try again or choose another photo.");
				return;
			}
			if (selected && selected.bitmap !== bitmap) {
				selected.bitmap.close();
			}
			const extension = blob.type === "image/webp" ? "webp" : "png";
			selected = {bitmap, position, file: new File([blob], "profile." + extension, {type: blob.type})};
			dialog.close();
			updatePreview("Cropped profile photo ready to upload.");
		}, "image/webp", 0.9);
	});

	form.addEventListener("submit", (event) => {
		if (loading || dialog.open) {
			event.preventDefault();
		}
	});
	form.addEventListener("formdata", (event) => {
		if (selected) {
			event.formData.set(input.name, selected.file);
		}
	});
}
