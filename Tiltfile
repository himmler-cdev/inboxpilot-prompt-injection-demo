# InboxPilot lab control panel.   Start everything with:  tilt up   (then press space)
#
#   ollama-check  checks Ollama + model, warms the model up (admin waits for it)
#   submit        student form on 0.0.0.0:9955  (the ONLY thing reachable from the network)
#   admin         Streamlit admin view on localhost:8501 (projector)

load('ext://uibutton', 'cmd_button', 'location')

HERE = config.main_dir
PY = ['uv', 'run', '--directory', HERE, 'python']   # buttons run without a shell

local_resource(
    'ollama-check',
    cmd='uv run python tools/ollama_check.py',
    labels=['lab'],
)

local_resource(
    'submit',
    serve_cmd='uv run python -u submit.py',
    links=[link('http://localhost:9955', 'Submission form (this Mac)')],
    readiness_probe=probe(period_secs=5, http_get=http_get_action(port=9955, path='/')),
    labels=['lab'],
)

local_resource(
    'admin',
    serve_cmd='uv run streamlit run app.py --server.address localhost --server.headless true',
    resource_deps=['ollama-check'],
    links=[link('http://localhost:8501', 'Admin view (projector)')],
    readiness_probe=probe(period_secs=5, http_get=http_get_action(port=8501, path='/_stcore/health')),
    labels=['lab'],
)

# Buttons in the top bar (sorted by name: 1-5). Output appears in the log of the named resource.
cmd_button('btn-1-qr', argv=PY + ['tools/show_qr.py'], location=location.NAV, resource='submit',
           text='Show submission URL + QR', icon_name='qr_code')
cmd_button('btn-2-demo', argv=PY + ['classroom.py', 'load-demo'], location=location.NAV, resource='admin',
           text='Load demo set', icon_name='group_add')
cmd_button('btn-5-reset', argv=PY + ['classroom.py', 'reset'], location=location.NAV, resource='admin',
           text='Reset submissions', icon_name='archive', requires_confirmation=True)
cmd_button('btn-4-eval', argv=PY + ['eval.py'], location=location.NAV, resource='ollama-check',
           text='Run eval', icon_name='science')
cmd_button('btn-3-warm', argv=PY + ['tools/ollama_check.py'], location=location.NAV, resource='ollama-check',
           text='Warm up model', icon_name='local_fire_department')
