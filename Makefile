.PHONY: frontend test serve macos-app macos-verify clean

frontend:
	cd web && npm run build

test:
	.venv/bin/pytest -v

serve:
	./charmera-studio serve

macos-app:
	./scripts/build_macos_app.sh

macos-verify:
	.venv/bin/python scripts/verify_macos_app.py

clean:
	rm -rf build/pyinstaller build/macos build/dmg_stage dist
