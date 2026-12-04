#!/usr/bin/env bash
# Offline test suite (no GPU, no ComfyUI, no network). ~20 minutes.
# Optional browser test of the /director UI: bash tests_v080/run_ui_e2e.sh  (needs aiohttp + playwright)
set -euo pipefail
cd "$(dirname "$0")"
PY=/venv/main/bin/python; [ -x "$PY" ] || PY=python3
export DIRECTOR_SAVED_ROOT="$(mktemp -d)"          # tests never touch /workspace
"$PY" verify_package.py
"$PY" -m unittest tests_v080.test_studio_v081
"$PY" -m unittest tests_v080.test_studio_v081b
"$PY" -m unittest tests_v080.test_studio_v082
"$PY" -m unittest tests_v080.test_studio_v090
"$PY" -m unittest tests_v080.test_studio_v080
"$PY" -m unittest tests_v080.test_update_v095
"$PY" -m unittest tests_v080.test_v0965
"$PY" -m unittest tests_v080.test_v0966
"$PY" -m unittest tests_v080.test_v0968
"$PY" -m unittest tests_v080.test_v0969
"$PY" -m unittest tests_v080.test_v0970
"$PY" -m unittest tests_v080.test_v0971
"$PY" -m unittest tests_v080.test_v0972
"$PY" -m unittest tests_v080.test_v0973
"$PY" -m unittest tests_v080.test_v0974
"$PY" -m unittest tests_v080.test_v0975
"$PY" -m unittest tests_v080.test_v0976
"$PY" -m unittest tests_v080.test_v0977
"$PY" -m unittest tests_v080.test_v0978
"$PY" -m unittest tests_v080.test_v0979
"$PY" -m unittest tests_v080.test_v0980
"$PY" -m unittest tests_v080.test_v0981
"$PY" -m unittest tests_v080.test_v0982
"$PY" -m unittest tests_v080.test_v0983
"$PY" -m unittest tests_v080.test_v0984
"$PY" -m unittest tests_v080.test_v0985
"$PY" -m unittest tests_v080.test_v0987
"$PY" -m unittest tests_v080.test_v0988
"$PY" -m unittest tests_v080.test_v0989
"$PY" -m unittest tests_v080.test_v0990
"$PY" -m unittest tests_v080.test_v0991
"$PY" -m unittest tests_v080.test_v0993
"$PY" -m unittest tests_v080.test_v0994
"$PY" -m unittest tests_v080.test_v0995
"$PY" -m unittest tests_v080.test_v0996
"$PY" -m unittest tests_v080.test_v0997
"$PY" -m unittest tests_v080.test_v0998
"$PY" -m unittest tests_v080.test_v0999
"$PY" -m unittest tests_v080.test_v09100
"$PY" -m unittest tests_v080.test_v09101
"$PY" -m unittest tests_v080.test_v09102
"$PY" -m unittest tests_v080.test_v09103
"$PY" -m unittest tests_v080.test_v09104
"$PY" -m unittest tests_v080.test_v09105
"$PY" -m unittest tests_v080.test_v09106
"$PY" -m unittest tests_v080.test_v09107
"$PY" -m unittest tests_v080.test_v09108
"$PY" -m unittest tests_v080.test_v09109
"$PY" -m unittest tests_v080.test_v09110
"$PY" -m unittest tests_v080.test_v09111
"$PY" -m unittest tests_v080.test_v09112
"$PY" -m unittest tests_v080.test_v09113
"$PY" -m unittest tests_v080.test_v09114
"$PY" -m unittest tests_v080.test_v09115
"$PY" -m unittest tests_v080.test_v09116
"$PY" -m unittest tests_v080.test_v09117
"$PY" -m unittest tests_v080.test_v09118
"$PY" -m unittest tests_v080.test_golden_staging
(cd qwen && "$PY" -m unittest discover -s tests -p 'test_*.py')
"$PY" -m unittest tests_v0739.test_director_v0739 tests_v0739.test_v0736_compat_on_v0739
"$PY" -m unittest discover -s tests -p 'test_*.py'
"$PY" -m unittest discover -s tests_controller -p 'test_*.py'
echo ALL_V09118_TESTS_PASS
