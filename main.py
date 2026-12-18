"""
app-inverse-v2: Create inverse operator for MEG/EEG source reconstruction.

Authors : Guiomar Niso (guiomar.niso@gmail.com)
          Antonio Caulín (antoniocaulinatienzar@gmail.com) https://github.com/AntonioCauAt
          Maximilien Chaumon https://github.com/dnacombo
          obVdo https://github.com/obVdo
Based on: https://github.com/guiomar/app-inverse-operator

Inputs : fwd.fif (from app-forward-v2),
         noise-cov.fif (from app-noise-covariance-v2),
         epochs or evoked FIF (for sensor info only).
Outputs: inv.fif
"""

import os
import sys

app_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(app_dir)
for search_path in [app_dir, parent_dir]:
    if os.path.isdir(os.path.join(search_path, 'brainlife_utils')):
        sys.path.insert(0, search_path)
        break

from brainlife_utils import (
    setup_matplotlib_backend,
    load_config,
    ensure_output_dirs,
    add_info_to_product,
    create_product_json,
)

setup_matplotlib_backend()
import mne

mne.set_log_level('WARNING')

# == SETUP ==
ensure_output_dirs('out_dir', 'out_report')
product_items = []

# == LOAD CONFIG ==
config = load_config()

# == LOAD FORWARD SOLUTION ==
fwd_file = config.get('forward') or ''
if not fwd_file or not os.path.isfile(fwd_file):
    add_info_to_product(product_items, f"FATAL: Forward solution not found: '{fwd_file}'.", "error")
    create_product_json(product_items)
    sys.exit(1)

try:
    fwd = mne.read_forward_solution(fwd_file)
    add_info_to_product(product_items, f"Forward: {fwd['nsource']} sources", "info")
except Exception as e:
    add_info_to_product(product_items, f"FATAL: Could not read forward solution: {e}", "error")
    create_product_json(product_items)
    sys.exit(1)

# == LOAD NOISE COVARIANCE ==
cov_file = config.get('noise_cov') or config.get('cov') or ''
# Brainlife may map the file as cov.fif or noise-cov.fif depending on registration
if cov_file and not os.path.isfile(cov_file):
    alt = os.path.join(os.path.dirname(cov_file), 'noise-cov.fif')
    if os.path.isfile(alt):
        cov_file = alt
if not cov_file or not os.path.isfile(cov_file):
    add_info_to_product(product_items, f"FATAL: Noise covariance not found: '{cov_file}'.", "error")
    create_product_json(product_items)
    sys.exit(1)

try:
    noise_cov = mne.read_cov(cov_file)
    add_info_to_product(product_items, f"Noise covariance: {noise_cov['nfree']} degrees of freedom", "info")
except Exception as e:
    add_info_to_product(product_items, f"FATAL: Could not read noise covariance: {e}", "error")
    create_product_json(product_items)
    sys.exit(1)

# == LOAD SENSOR INFO ==
epochs_file = config.get('epo') or config.get('epochs') or None
evoked_file = config.get('evoked') or None

info = None
try:
    if epochs_file and os.path.isfile(epochs_file):
        info = mne.read_epochs(epochs_file, preload=False).info
        add_info_to_product(product_items, f"Sensor info from epochs: {len(info['ch_names'])} channels", "info")
    elif evoked_file and os.path.isfile(evoked_file):
        info = mne.read_evokeds(evoked_file)[0].info
        add_info_to_product(product_items, f"Sensor info from evoked: {len(info['ch_names'])} channels", "info")
    else:
        add_info_to_product(product_items, "FATAL: No sensor data found. Set 'epo' or 'evoked' in config.", "error")
        create_product_json(product_items)
        sys.exit(1)
except Exception as e:
    add_info_to_product(product_items, f"FATAL: Could not load sensor info: {e}", "error")
    create_product_json(product_items)
    sys.exit(1)

# == MAKE INVERSE OPERATOR ==
_loose = config.get('loose')
try:
    loose = float(_loose) if _loose not in (None, '', 'None', 'auto') else 'auto'
except (TypeError, ValueError) as e:
    add_info_to_product(product_items, f"FATAL: Invalid 'loose' value '{_loose}': {e}", "error")
    create_product_json(product_items)
    sys.exit(1)

_depth = config.get('depth')
try:
    if _depth in (None, ''):
        depth = 0.8                          # default
    elif str(_depth).lower() == 'none':
        depth = None                         # explicit: no depth weighting
    else:
        depth = float(_depth)
except (TypeError, ValueError) as e:
    add_info_to_product(product_items, f"FATAL: Invalid 'depth' value '{_depth}': {e}", "error")
    create_product_json(product_items)
    sys.exit(1)

_rank = config.get('rank')
if _rank in (None, '', 'None', 'auto'):
    rank = None
elif _rank == 'info':
    rank = 'info'
elif _rank == 'full':
    rank = 'full'
else:
    rank = None

try:
    inverse_operator = mne.minimum_norm.make_inverse_operator(
        info, fwd, noise_cov, loose=loose, depth=depth, rank=rank
    )
    add_info_to_product(
        product_items,
        f"Inverse operator: loose={loose}, depth={depth}, rank={rank}",
        "info"
    )
except Exception as e:
    add_info_to_product(product_items, f"FATAL: make_inverse_operator failed: {e}", "error")
    create_product_json(product_items)
    sys.exit(1)

# == SAVE INVERSE OPERATOR ==
inv_path = os.path.join('out_dir', 'inv.fif')
try:
    mne.minimum_norm.write_inverse_operator(inv_path, inverse_operator, overwrite=True)
    # Spec requires the written file to load with its MNE reader before
    # success is reported, so a truncated or corrupt write fails here
    # rather than three apps downstream.
    mne.minimum_norm.read_inverse_operator(inv_path)
    add_info_to_product(product_items, f"Saved: {inv_path}", "info")
except Exception as e:
    add_info_to_product(product_items, f"FATAL: Could not save inverse operator: {e}", "error")
    create_product_json(product_items)
    sys.exit(1)

# == SAVE REPORT ==
report = mne.Report(title='Inverse Operator Report')
# Each section is a by-product: a failure is a warning and the others still go in.
_sections = [
    ('Parameters', lambda: report.add_html(
        '<table class="table table-sm">'
        f'<tr><th>loose</th><td>{loose}</td></tr><tr><th>depth</th><td>{depth}</td></tr>'
        f'<tr><th>rank</th><td>{rank}</td></tr>'
        f'<tr><th>sources</th><td>{inverse_operator["nsource"]}</td></tr>'
        f'<tr><th>channels</th><td>{len(inverse_operator["info"]["ch_names"])}</td></tr></table>',
        title='Parameters')),
    ('Inverse operator', lambda: report.add_inverse_operator(
        inverse_operator, title='Inverse operator', plot=False)),
    ('Forward solution', lambda: report.add_forward(fwd, title='Forward solution')),
    ('Noise covariance', lambda: report.add_covariance(noise_cov, info=info,
                                                      title='Noise covariance')),
]
for _name, _add in _sections:
    try:
        _add()
    except Exception as e:
        add_info_to_product(product_items, f"Could not add '{_name}' to the report: {e}", "warning")
# A failed report must not cost us product.json: the real output is
# already on disk by this point, and an unguarded failure here would
# exit with a bare traceback and no diagnostics at all.
try:
    report.save(os.path.join('out_report', 'report.html'), overwrite=True, open_browser=False)
except Exception as e:
    add_info_to_product(product_items, f"Could not save HTML report: {e}", "warning")

add_info_to_product(product_items, "Inverse operator computed successfully.", "success")
create_product_json(product_items)
print("Done.")
