PYTHON ?= python3

.PHONY: test validate verify-generated regenerate package verify-package check-scripts

test: check-scripts validate verify-generated verify-package
	$(PYTHON) -B -m unittest discover -s tests

check-scripts:
	git diff --check
	@for file in scripts/*.sh; do [ -f "$$file" ] && bash -n "$$file" || true; done

validate:
	$(PYTHON) -B scripts/validate_skills.py

regenerate:
	$(PYTHON) -B scripts/build_metadata.py

verify-generated:
	$(PYTHON) -B scripts/build_metadata.py --check

package:
	$(PYTHON) -B scripts/package_skills.py

verify-package:
	$(PYTHON) -B scripts/package_skills.py --check
