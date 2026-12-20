// ============================================================
// AccessRoute — Unified Admin Console & Live Obstacle Intelligence
// Reuses AccessRouteShared API / SQLite DB + localStorage fallback
// ============================================================

(function () {
    'use strict';

    const Shared = window.AccessRouteShared;
    const I18n = window.AccessRouteI18n || null;
    const { NODE_EMOJIS, NODE_ICONS, REASON_LABELS } = Shared;

    const PROFILES = {
        manual: { stepFree: true, maxSlope: 8,   minWidth: 75, label: 'Manual Wheelchair' },
        std112: { stepFree: true, maxSlope: 8.3, minWidth: 80, label: '1:12 Std (8.3%)' },
        power:  { stepFree: true, maxSlope: 10,  minWidth: 80, label: 'Power Wheelchair' },
        custom: { stepFree: true, maxSlope: 10,  minWidth: 70, label: 'Custom' },
    };

    // ============================================================
    // 1. APPLICATION STATE
    // ============================================================

    let backendOnline = false;
    let NODES = JSON.parse(JSON.stringify(Shared.FALLBACK_NODES));
    let EDGES = JSON.parse(JSON.stringify(Shared.FALLBACK_EDGES));
    let FACILITIES = JSON.parse(JSON.stringify(Shared.FALLBACK_FACILITIES));
    let VERIFIED_HAZARDS = [];
    const activeBarriers = new Map(); // Wheelchair Navigator Map barriers (Admin/User verified)
    const blindBarriers = new Map();  // Blind Navigator Map barriers (Blind reports/memory)
    let dualMaps = null;
    let reportHistory = [];
    let wheelchairBarriersList = [];
    let buildingsCache = JSON.parse(JSON.stringify(Shared.FALLBACK_BUILDINGS || []));
    let mapsCache = [];
    let activeMapId = 'main-campus';
    let mapAuthUser = null;
    let adminNeedsSetup = false;
    let pendingMapAction = null;
    let notificationsCache = [];
    let analyticsCache = null;
    let auditLogsCache = [];
    let selectedBuildingId = 'bldg-academic';
    let notifSocket = null;
    let wsReconnectTimer = null;
    let observationsCache = [];
    let assistanceCache = [];

    let currentRoute = null;
    let activeFloor = 'both';
    let currentScreen = 'dashboard';
    let currentProfile = 'std112';
    let intelStatusFilter = 'ALL';
    let intelSourceFilter = 'ALL';

    const $ = s => document.querySelector(s);
    const $$ = s => document.querySelectorAll(s);

    function currentLang() {
        return I18n ? I18n.getLang() : 'en';
    }

    function t(key, ...args) {
        if (!I18n) return typeof key === 'string' ? key : '';
        const val = I18n.t(key, currentLang());
        return typeof val === 'function' ? val(...args) : val;
    }

    function localizedNode(nodeId, fallbackName) {
        return I18n ? I18n.nodeName(nodeId, fallbackName, currentLang()) : (fallbackName || nodeId);
    }

    function localizedBuilding(bldgId, fallbackName) {
        return I18n ? I18n.buildingName(bldgId, fallbackName, currentLang()) : (fallbackName || bldgId);
    }

    function localizedFacility(edgeId, fallbackName) {
        return I18n ? I18n.facilityName(edgeId, fallbackName, currentLang()) : (fallbackName || edgeId);
    }

    function localizedFacLoc(edgeId, fallbackLoc) {
        return I18n ? I18n.facilityLocation(edgeId, fallbackLoc, currentLang()) : (fallbackLoc || '');
    }

    function localizedReason(reasonKey, fallback) {
        return I18n ? I18n.reasonLabel(reasonKey, fallback || REASON_LABELS[reasonKey] || reasonKey, currentLang()) : (REASON_LABELS[reasonKey] || fallback || reasonKey);
    }

    function localizedEdgeType(typeKey) {
        return I18n ? I18n.edgeTypeLabel(typeKey, currentLang()) : typeKey;
    }

    function localizedBuildingDesc(bldgId, fallback) {
        return I18n ? I18n.buildingDesc(bldgId, fallback, currentLang()) : (fallback || '');
    }

    function localizedEdgeLabel(edgeId, fallback) {
        return I18n ? I18n.edgeLabel(edgeId, fallback, currentLang()) : (fallback || edgeId);
    }

    function localizedAuditTitle(itemNum, fallback) {
        return I18n ? I18n.auditTitle(itemNum, fallback, currentLang()) : fallback;
    }

    function localizedAuditCriterion(itemNum, fallback) {
        return I18n ? I18n.auditCriterion(itemNum, fallback, currentLang()) : (fallback || '');
    }

    function localizedStatus(val) {
        return I18n ? I18n.statusLabel(val, currentLang()) : val;
    }

    function localeTag() {
        const l = currentLang();
        return l === 'te' ? 'te-IN' : (l === 'hi' ? 'hi-IN' : 'en-IN');
    }

    function escHtml(val) {
        return String(val == null ? '' : val)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function isAdminPasswordSession() {
        return Boolean(mapAuthUser && mapAuthUser.role === 'admin' && mapAuthUser.authMethod !== 'security_key');
    }

    function renderAdminPwBox() {
        const authSec = $('#map-unlock-auth-section');
        const ftSec = $('#admin-first-time-section');
        const cpSec = $('#admin-change-pw-section');
        const lockedNote = $('#admin-change-locked-note');
        const forceBanner = $('#admin-force-change-banner');
        const signOutBtn = $('#map-unlock-signout');
        const cancelBtn = $('#map-unlock-cancel');
        const isAdminPw = isAdminPasswordSession();

        if (authSec) authSec.classList.toggle('hidden', isAdminPw);
        if (signOutBtn) signOutBtn.classList.toggle('hidden', !mapAuthUser);
        if (cancelBtn) cancelBtn.textContent = mapAuthUser ? 'Close' : 'Cancel';

        if (isAdminPw) {
            if (ftSec) ftSec.classList.add('hidden');
            if (cpSec) cpSec.classList.remove('hidden');
            if (lockedNote) lockedNote.classList.add('hidden');
            if (forceBanner) forceBanner.classList.toggle('hidden', !mapAuthUser.mustChangePassword);
        } else if (adminNeedsSetup) {
            if (ftSec) ftSec.classList.remove('hidden');
            if (cpSec) cpSec.classList.add('hidden');
            if (lockedNote) lockedNote.classList.add('hidden');
        } else {
            if (ftSec) ftSec.classList.add('hidden');
            if (cpSec) cpSec.classList.add('hidden');
            if (lockedNote) lockedNote.classList.remove('hidden');
        }
    }

    function updateMapLockUI() {
        const sideBtn = $('#btn-map-auth-status');
        const sidePwBtn = $('#btn-sidebar-change-pw');
        const edPill = $('#ed-lock-pill');
        const edPwBtn = $('#btn-ed-change-pw');
        const isAdminPw = isAdminPasswordSession();
        if (mapAuthUser) {
            const label = mapAuthUser.displayName || mapAuthUser.username;
            if (sideBtn) {
                sideBtn.classList.add('unlocked');
                sideBtn.innerHTML = `🔓 <span>${escHtml(label)} · Lock</span>`;
            }
            if (edPill) {
                edPill.textContent = `🔓 Unlocked: ${label}`;
                edPill.style.background = '#DCFCE7';
                edPill.style.color = '#15803D';
            }
        } else {
            if (sideBtn) {
                sideBtn.classList.remove('unlocked');
                sideBtn.innerHTML = '🔒 <span>Admin / Staff Sign In</span>';
            }
            if (edPill) {
                edPill.textContent = '🔒 Locked (Key/Login required)';
                edPill.style.background = '#FEF3C7';
                edPill.style.color = '#B45309';
            }
        }
        if (sidePwBtn) sidePwBtn.classList.toggle('hidden', !isAdminPw);
        if (edPwBtn) edPwBtn.classList.toggle('hidden', !isAdminPw);
        renderAdminPwBox();
    }

    function openMapUnlockModal(afterUnlock = null, msg = '', opts = {}) {
        pendingMapAction = afterUnlock;
        const errEl = $('#map-unlock-error');
        const okEl = $('#map-unlock-success');
        if (okEl) okEl.classList.add('hidden');
        if (errEl) {
            if (msg) {
                errEl.textContent = msg;
                errEl.classList.remove('hidden');
            } else {
                errEl.classList.add('hidden');
            }
        }
        ['#unlock-password', '#unlock-security-key', '#ft-current-password', '#ft-new-password', '#ft-confirm-password', '#cp-current-password', '#cp-new-password', '#cp-confirm-password'].forEach(sel => {
            const el = $(sel);
            if (el) el.value = '';
        });
        renderAdminPwBox();
        const modal = $('#map-unlock-modal');
        if (modal) modal.classList.remove('hidden');
        if (opts.focusChangePw && isAdminPasswordSession() && $('#cp-current-password')) {
            setTimeout(() => { try { $('#cp-current-password').focus(); } catch (e) {} }, 60);
        }
        // Sync latest adminNeedsSetup / session status quietly
        if (Shared.apiRequest) {
            Shared.apiRequest('/api/auth/me').then(me => {
                if (!me) return;
                adminNeedsSetup = Boolean(me.adminNeedsSetup);
                if (me.authenticated && me.user) {
                    mapAuthUser = me.user;
                } else if (!me.authenticated) {
                    mapAuthUser = null;
                }
                updateMapLockUI();
            }).catch(() => {});
        }
    }

    function ensureMapAuth(actionFn) {
        if (mapAuthUser) {
            actionFn();
            return;
        }
        openMapUnlockModal(actionFn);
    }

    function openAddMapModal() {
        const errEl = $('#add-map-error');
        if (errEl) errEl.classList.add('hidden');
        if ($('#new-map-name')) $('#new-map-name').value = '';
        if ($('#new-map-id')) $('#new-map-id').value = '';
        if ($('#new-map-desc')) $('#new-map-desc').value = '';
        if ($('#new-map-template')) $('#new-map-template').value = 'blank';
        if ($('#new-map-activate')) $('#new-map-activate').checked = true;
        const modal = $('#add-map-modal');
        if (modal) modal.classList.remove('hidden');
    }

    function refreshEditorMapSelect() {
        const sel = $('#ed-map-select');
        if (!sel) return;
        const rows = mapsCache.length ? mapsCache : [{ id: activeMapId || 'main-campus', name: 'Main Campus (5 Buildings)', isActive: true }];
        sel.innerHTML = rows.map(m => `<option value="${escHtml(m.id)}" ${m.id === activeMapId ? 'selected' : ''}>${escHtml(m.name)}${m.isActive ? ' ★' : ''} (${m.nodeCount || 0} pts)</option>`).join('');
    }

    function handleApiError(err, fallbackMsg, retryFn = null) {
        const status = err && err.status;
        if (status === 401) {
            mapAuthUser = null;
            if (Shared.clearAuthSession) Shared.clearAuthSession();
            updateMapLockUI();
            openMapUnlockModal(retryFn, err.message || 'Sign in as Admin/Staff or enter the Security Key.');
            return;
        }
        if (status === 429) {
            showToast(t('admAuthToast429', err.message), 'warning', 5000);
            return;
        }
        showToast((err && err.message) || fallbackMsg || 'Request failed', 'danger');
    }

    function connectStaffWebSocket() {
        if (wsReconnectTimer) { clearTimeout(wsReconnectTimer); wsReconnectTimer = null; }
        const pill = $('#ws-live-pill');
        const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const url = `${proto}//${window.location.host}/ws/notifications`;
        try {
            if (notifSocket) { try { notifSocket.close(); } catch (e) {} }
            notifSocket = new WebSocket(url);
            notifSocket.onopen = () => {
                if (pill) pill.innerHTML = `<span class="live-dot"></span> ${escHtml(t('admWsConnected'))}`;
            };
            notifSocket.onmessage = async (ev) => {
                try {
                    const msg = JSON.parse(ev.data);
                    if (msg.type === 'barrier_reported' && msg.notification) {
                        notificationsCache.unshift(msg.notification);
                        showToast(t('admWsBarrierToast', msg.notification.location, msg.notification.edge_id), 'warning', 6000);
                        await syncCampusFromSource();
                        refreshAll();
                    }
                } catch (e) {}
            };
            notifSocket.onclose = () => {
                if (pill) pill.innerHTML = `<span class="live-dot"></span> ${escHtml(t('admLiveSync'))}`;
            };
        } catch (e) {}
    }

    function applyPageLanguage(lang) {
        if (!I18n) return;
        I18n.setLang(lang);
        I18n.applyDomTranslations(document, lang);
        $$('.lang-btn').forEach(btn => btn.classList.toggle('active', btn.dataset.lang === lang));
        const prevSrc = $('#source') ? $('#source').value : 'main-gate';
        const prevDst = $('#destination') ? $('#destination').value : 'seminar-hall';
        populateDropdowns();
        if (prevSrc && NODES[prevSrc] && $('#source')) $('#source').value = prevSrc;
        if (prevDst && NODES[prevDst] && $('#destination')) $('#destination').value = prevDst;
        const pill = $('#ws-live-pill');
        if (pill) {
            const connected = notifSocket && notifSocket.readyState === WebSocket.OPEN;
            pill.innerHTML = `<span class="live-dot"></span> ${escHtml(connected ? t('admWsConnected') : t('admLiveSync'))}`;
        }
        const dashPending = $('#dash-pending-summary');
        if (dashPending) {
            const pendingCount = (observationsCache || []).filter(o => o.verification_status === 'Pending Verification').length +
                wheelchairBarriersList.filter(b => (b.verificationStatus || 'pending') === 'pending').length;
            dashPending.textContent = t('lblPendingWord', pendingCount);
        }
        refreshAll();
        if (currentRoute) findRoute(false);
    }

    // ============================================================
    // 2. DATA SYNCHRONIZATION (SQLite Backend + Fallback Dual-Map)
    // ============================================================

    function applyCampusPayload(data) {
        backendOnline = Boolean(data.backendOnline);
        const nodesMap = data.nodesMap || (() => {
            const m = {};
            (data.nodes || []).forEach(n => { m[n.id] = n; });
            return m;
        })();
        const payload = { nodesMap, ...data };
        dualMaps = data.dualMaps || Shared.createDualCampusMaps(payload);
        window.AccessRouteDualMaps = dualMaps;

        NODES = dualMaps.wheelchairMap.nodes;
        EDGES = dualMaps.wheelchairMap.edges;
        FACILITIES = data.facilities;
        VERIFIED_HAZARDS = []; // Never mix Blind observations onto Wheelchair map

        activeBarriers.clear();
        dualMaps.wheelchairMap.barriers.forEach((b, k) => activeBarriers.set(k, b));

        blindBarriers.clear();
        dualMaps.blindMap.barriers.forEach((b, k) => blindBarriers.set(k, b));

        if (Array.isArray(data.maps)) mapsCache = data.maps;
        if (data.activeMapId) activeMapId = data.activeMapId;
        if (Array.isArray(data.buildings) && data.buildings.length > 0) {
            buildingsCache = data.buildings;
        }
        wheelchairBarriersList = Array.isArray(data.wheelchairBarriers) ? data.wheelchairBarriers : [];

        if (Array.isArray(data.barrierHistory) && data.barrierHistory.length > 0) {
            reportHistory = data.barrierHistory.map(r => ({
                ...r,
                scope: r.scope || 'wheelchair',
                reportedAt: r.createdAt ? new Date(r.createdAt) : new Date(),
                facility: FACILITIES.find(f => f.edgeId === r.edgeId) || { name: r.facilityName || r.edgeId, icon: r.facilityIcon || '🚧' },
            }));
        } else if (!backendOnline) {
            // Preserve in-memory history in static mode
        } else {
            reportHistory = [];
        }

        const pendingBadge = $('#nav-pending-badge');
        const pendingObsCount = data.pendingObservationCount || 0;
        const pendingWcCount = wheelchairBarriersList.filter(b => (b.verificationStatus || 'pending') === 'pending').length;
        const pendingCount = pendingObsCount + pendingWcCount;
        if (pendingBadge) {
            pendingBadge.textContent = pendingCount;
            pendingBadge.classList.toggle('hidden', pendingCount === 0);
        }
        const dashPending = $('#dash-pending-summary');
        if (dashPending) {
            dashPending.textContent = t('lblPendingWord', pendingCount);
        }
        const statBuildings = $('#stat-buildings');
        if (statBuildings) statBuildings.textContent = buildingsCache.length || 5;
        const statAvgAudit = $('#stat-avg-audit');
        if (statAvgAudit && buildingsCache.length > 0) {
            const avg = Math.round(buildingsCache.reduce((s, b) => s + (b.score || 0), 0) / buildingsCache.length);
            statAvgAudit.textContent = `${avg}%`;
        }
    }

    async function syncCampusFromSource() {
        const data = await Shared.loadCampusData();
        applyCampusPayload(data);
        if (backendOnline) {
            try {
                const [obsRes, assistRes, notifRes] = await Promise.all([
                    Shared.apiRequest('/api/observations?navMode=blind'),
                    Shared.apiRequest('/api/assistance'),
                    Shared.apiRequest('/api/notifications?limit=25'),
                ]);
                observationsCache = obsRes.observations || [];
                assistanceCache = assistRes.requests || [];
                notificationsCache = notifRes.notifications || [];
            } catch (e) {}
        } else {
            observationsCache = Shared.readLocalObservations();
            assistanceCache = [];
        }
        Shared.writeLocalBarriers(activeBarriers, 'wheelchair');
        Shared.writeLocalBarriers(blindBarriers, 'blind');
    }

    async function reportBarrier(edgeId, reason, reporter, notes, scope = 'wheelchair') {
        const targetScope = scope === 'blind' ? 'blind' : 'wheelchair';
        if (backendOnline) {
            const res = await Shared.apiRequest('/api/barriers', {
                method: 'POST',
                body: JSON.stringify({
                    edgeId,
                    reason,
                    reportedBy: reporter || 'Campus Admin',
                    notes: notes || '',
                    scope: targetScope,
                }),
            });
            applyCampusPayload({ backendOnline: true, nodesMap: NODES, ...res.campus });
        } else {
            const info = {
                scope: targetScope,
                reason,
                reportedAt: new Date(),
                reportedBy: reporter || 'Campus Admin',
                notes: notes || '',
                affectsWheelchair: targetScope === 'wheelchair',
                affectsBlind: targetScope === 'blind',
            };
            const targetMap = targetScope === 'blind' ? blindBarriers : activeBarriers;
            targetMap.set(edgeId, info);
            reportHistory.unshift({ ...info, edgeId, action: 'reported', facility: FACILITIES.find(f => f.edgeId === edgeId) });
            Shared.writeLocalBarriers(targetMap, targetScope);
        }
    }

    async function clearBarrier(edgeId, scope = 'wheelchair') {
        const targetScope = scope === 'blind' ? 'blind' : 'wheelchair';
        if (backendOnline) {
            const res = await Shared.apiRequest(`/api/barriers/${encodeURIComponent(edgeId)}?scope=${encodeURIComponent(targetScope)}`, { method: 'DELETE' });
            applyCampusPayload({ backendOnline: true, nodesMap: NODES, ...res.campus });
        } else {
            const targetMap = targetScope === 'blind' ? blindBarriers : activeBarriers;
            const info = targetMap.get(edgeId);
            targetMap.delete(edgeId);
            if (info) {
                reportHistory.unshift({ ...info, scope: targetScope, edgeId, action: 'cleared', clearedAt: new Date(), facility: FACILITIES.find(f => f.edgeId === edgeId) });
            }
            Shared.writeLocalBarriers(targetMap, targetScope);
        }
    }

    function getBarrierAge(reportedAt) {
        const d = reportedAt instanceof Date ? reportedAt : new Date(reportedAt);
        const mins = Math.floor((Date.now() - d.getTime()) / 60000);
        if (mins < 1) return t('ageJustNow');
        if (mins < 60) return t('ageMinsAgo', mins);
        const hrs = Math.floor(mins / 60);
        if (hrs < 24) return t('ageHrsAgo', hrs);
        return t('ageDaysAgo', Math.floor(hrs / 24));
    }

    function getVerification(reportedAt) {
        const d = reportedAt instanceof Date ? reportedAt : new Date(reportedAt);
        const mins = (Date.now() - d.getTime()) / 60000;
        if (mins < 30) return { status: 'fresh', label: localizedStatus('Fresh'), color: '#16A34A' };
        if (mins < 120) return { status: 'aging', label: localizedStatus('Needs re-check'), color: '#EA580C' };
        return { status: 'stale', label: localizedStatus('Stale — verify'), color: '#DC2626' };
    }

    // ============================================================
    // 3. SCREEN RENDERING
    // ============================================================

    function navigateTo(screen) {
        if (!screen) return;
        if (screen === 'map-editor' && !mapAuthUser) {
            openMapUnlockModal(() => navigateTo('map-editor'));
            return;
        }
        currentScreen = screen;
        $$('.screen').forEach(s => s.classList.remove('active'));
        const el = $(`#screen-${screen}`);
        if (el) el.classList.add('active');
        $$('.nav-item').forEach(n => n.classList.toggle('active', n.dataset.screen === screen));
        const sb = $('#admin-sidebar'), bd = $('#sidebar-backdrop');
        if (sb) sb.classList.remove('open');
        if (bd) bd.classList.add('hidden');
        if (screen === 'dashboard') renderDashboard();
        if (screen === 'route-planner') refreshMap();
        if (screen === 'report-barrier') renderReportScreen();
        if (screen === 'infrastructure') renderInfrastructure();
        if (screen === 'building-audit') renderBuildingAudit();
        if (screen === 'obstacle-intelligence') renderObstacleIntelligence();
        if (screen === 'analytics') renderAnalytics();
        if (screen === 'security-audit') renderSecurityAudit();
        if (screen === 'map-editor') renderMapEditor();
    }

    function renderDashboard() {
        $('#dash-timestamp').textContent = new Date().toLocaleString(localeTag());
        $('#stat-barriers').textContent = activeBarriers.size;
        $('#stat-nodes').textContent = Object.keys(NODES).length;
        $('#stat-edges').textContent = EDGES.length;

        const bc = $('#stat-card-barriers');
        bc.className = activeBarriers.size > 0 ? 'stat-card stat-danger' : 'stat-card stat-success';

        const notifBox = $('#dash-staff-notifs');
        if (notifBox) {
            if (!notificationsCache || notificationsCache.length === 0) {
                notifBox.innerHTML = `<p class="empty-state">${escHtml(t('admNotifNone'))}</p>`;
            } else {
                notifBox.innerHTML = notificationsCache.slice(0, 6).map(n => `
                    <div class="report-entry ${n.acknowledged_at ? 'cleared-report' : 'active-report'}">
                        ${n.image_reference ? `<img src="${escHtml(n.image_reference)}" alt="Barrier photo" class="notif-thumb" data-zoom-img="${escHtml(n.image_reference)}" style="width:52px;height:40px;object-fit:cover;border-radius:6px;cursor:pointer;">` : '<span class="re-icon">🔔</span>'}
                        <div class="re-info">
                            <div class="re-title">${escHtml(n.location || n.edge_id)} — ${escHtml(localizedReason(n.reason))}</div>
                            <div class="re-meta">${escHtml(t('byWord'))} ${escHtml(n.reported_by)} · ${new Date(n.created_at).toLocaleString(localeTag())}</div>
                        </div>
                        ${n.acknowledged_at
                            ? `<span class="re-badge" style="background:#DCFCE7;color:#16A34A">${escHtml(t('admAcked'))}</span>`
                            : `<button type="button" class="re-btn" data-ack-notif="${escHtml(n.notification_id)}">${escHtml(t('admBtnAck'))}</button>`}
                    </div>
                `).join('');
                notifBox.querySelectorAll('[data-ack-notif]').forEach(btn => {
                    btn.addEventListener('click', async () => {
                        try {
                            await Shared.apiRequest(`/api/notifications/${encodeURIComponent(btn.dataset.ackNotif)}/ack`, { method: 'PATCH' });
                            await syncCampusFromSource();
                            renderDashboard();
                        } catch (e) { handleApiError(e); }
                    });
                });
                notifBox.querySelectorAll('[data-zoom-img]').forEach(img => {
                    img.addEventListener('click', () => {
                        $('#intel-full-img').src = img.dataset.zoomImg;
                        $('#intel-image-modal').classList.remove('hidden');
                    });
                });
            }
        }

        const fc = $('#dash-facility-cards');
        fc.innerHTML = FACILITIES.map(f => {
            const isBlocked = activeBarriers.has(f.edgeId);
            const info = activeBarriers.get(f.edgeId);
            return `<div class="facility-card ${isBlocked ? 'blocked' : ''}">
                <span class="fc-icon">${f.icon}</span>
                <div class="fc-info">
                    <div class="fc-name">${escHtml(localizedFacility(f.edgeId, f.name))}</div>
                    <div class="fc-status ${isBlocked ? 'blocked-text' : ''}">${isBlocked ? escHtml(localizedReason(info.reason)) + ' · ' + getBarrierAge(info.reportedAt) : escHtml(t('lblOperational'))}</div>
                </div>
                <span class="fc-badge ${isBlocked ? 'blocked-badge' : 'ok'}">${isBlocked ? escHtml(t('lblBlocked')) : escHtml(t('lblOk'))}</span>
            </div>`;
        }).join('');

        const rr = $('#dash-recent-reports');
        if (reportHistory.length === 0) {
            rr.innerHTML = `<p class="empty-state">${escHtml(t('admNoReports'))}</p>`;
        } else {
            rr.innerHTML = reportHistory.slice(0, 8).map(r => {
                const isActive = r.action === 'reported';
                const v = isActive ? getVerification(r.reportedAt) : null;
                const facName = r.facility ? localizedFacility(r.edgeId, r.facility.name) : t('admUnknownLoc');
                return `<div class="report-entry ${isActive ? 'active-report' : 'cleared-report'}">
                    <span class="re-icon">${r.facility ? r.facility.icon : '🚧'}</span>
                    <div class="re-info">
                        <div class="re-title">${escHtml(facName)} — ${escHtml(isActive ? t('lblBlocked') : t('lblCleared'))}</div>
                        <div class="re-meta">${escHtml(localizedReason(r.reason))} · ${getBarrierAge(r.reportedAt)} · ${escHtml(t('byWord'))} ${escHtml(r.reportedBy)}</div>
                    </div>
                    ${isActive && v ? `<span class="re-badge ${v.status}">${escHtml(v.label)}</span>` : ''}
                    ${isActive ? `<span class="re-badge fresh">${escHtml(t('admActionActive'))}</span>` : `<span class="re-badge" style="background:#DCFCE7;color:#16A34A">${escHtml(t('lblCleared'))}</span>`}
                </div>`;
            }).join('');
        }
    }

    // --- Route Planner ---
    function populateDropdowns() {
        const src = $('#source'), dst = $('#destination');
        const floors = { 0: [], 1: [] };
        for (const [, node] of Object.entries(NODES)) {
            if (node.type !== 'junction') floors[node.floor].push(node);
        }
        for (const select of [src, dst]) {
            select.innerHTML = '';
            for (const [floor, nodes] of Object.entries(floors)) {
                const group = document.createElement('optgroup');
                group.label = floor === '0' ? t('floorGroup0') : t('floorGroup1');
                for (const node of nodes) {
                    const opt = document.createElement('option');
                    opt.value = node.id;
                    opt.textContent = `${node.emoji || NODE_EMOJIS[node.id] || NODE_ICONS[node.type] || ''} ${localizedNode(node.id, node.name)}`;
                    group.appendChild(opt);
                }
                select.appendChild(group);
            }
        }
        src.value = 'main-gate';
        dst.value = 'seminar-hall';
    }

    function getConstraints() {
        return {
            mode: 'wheelchair',
            stepFree: $('#chk-step-free').checked,
            maxSlope: parseFloat($('#slider-slope').value),
            minWidth: parseInt($('#slider-width').value, 10),
        };
    }

    function speakCurrentAdminRoute() {
        if (!I18n) return;
        const src = $('#source').value, dst = $('#destination').value;
        const dstName = localizedNode(dst, NODES[dst]?.name || dst);
        if (!currentRoute) {
            I18n.speakText(t('speakNoRoute', dstName), currentLang());
            return;
        }
        const srcName = localizedNode(src, NODES[src]?.name || src);
        const parts = [t('speakRouteIntro', srcName, dstName, currentRoute.totalDistance, currentRoute.edges.length)];
        currentRoute.edges.forEach((edge, i) => {
            const fId = currentRoute.path[i], tId = currentRoute.path[i + 1];
            const fName = localizedNode(fId, NODES[fId]?.name || fId);
            const tName = localizedNode(tId, NODES[tId]?.name || tId);
            parts.push(t('speakStepLine', i + 1, currentRoute.edges.length, fName, tName, localizedEdgeLabel(edge.id, edge.label), edge.distance));
        });
        I18n.speakText(parts.join(' '), currentLang());
    }

    function findRoute(shouldSpeak = true) {
        const source = $('#source').value, destination = $('#destination').value;
        if (source === destination) {
            $('#route-details').innerHTML = `<p class="empty-state">${t('samePlaceMsg')}</p>`;
            currentRoute = null;
            refreshMap();
            return;
        }
        const constraints = getConstraints();
        const t0 = performance.now();
        const route = Shared.astarRoute(NODES, EDGES, activeBarriers, source, destination, constraints);
        const elapsed = (performance.now() - t0).toFixed(1);
        currentRoute = route;
        refreshMap();

        if (route) {
            showRouteFound(route, constraints, elapsed);
            $('#safety-alert-overlay').classList.add('hidden');
            if (shouldSpeak && I18n) speakCurrentAdminRoute();
            if (backendOnline) {
                Shared.apiRequest('/api/route', {
                    method: 'POST',
                    body: JSON.stringify({
                        source,
                        destination,
                        stepFree: constraints.stepFree,
                        maxSlope: constraints.maxSlope,
                        minWidth: constraints.minWidth,
                        profile: currentProfile,
                        mode: 'wheelchair',
                    }),
                }).catch(() => {});
            }
        } else {
            showRouteNotFound(source, destination, constraints);
            showSafetyAlert();
            if (shouldSpeak && I18n) speakCurrentAdminRoute();
        }
    }

    function showRouteFound(route, constraints, time) {
        const steps = [];
        const warnings = [];
        for (let i = 0; i < route.edges.length; i++) {
            const edge = route.edges[i];
            const toNode = NODES[route.path[i + 1]];
            let icon = '➡️';
            if (edge.type === 'lift') icon = '🛗';
            else if (edge.type === 'ramp') icon = '♿';
            else if (edge.type === 'stairs') icon = '🪜';
            else if (edge.type === 'door') icon = '🚪';
            const fromNode = NODES[route.path[i]];
            const fromNm = localizedNode(route.path[i], fromNode.name);
            const toNm = localizedNode(route.path[i + 1], toNode.name);
            if (edge.slope > 5 && edge.slope <= constraints.maxSlope) warnings.push(t('admSlopeWarn', localizedEdgeLabel(edge.id, edge.label), edge.slope));
            if (edge.width < 85 && edge.width >= constraints.minWidth) warnings.push(t('admTightWarn', toNm, edge.width));
            steps.push({
                icon,
                from: `${fromNode.emoji || NODE_EMOJIS[route.path[i]] || ''} ${fromNm}`.trim(),
                to: `${toNode.emoji || NODE_EMOJIS[route.path[i + 1]] || ''} ${toNm}`.trim(),
                detail: `${localizedEdgeType(edge.type)} · ${localizedEdgeLabel(edge.id, edge.label)}`,
                distance: edge.distance,
            });
        }
        const estTime = Math.ceil(route.totalDistance / 58);
        let warningHTML = '';
        if (warnings.length) {
            warningHTML = `<div class="route-summary route-warning"><h4>${escHtml(t('noticesHeader'))}</h4>${warnings.map(w => `<p style="font-size:0.78rem;color:#9A3412">• ${escHtml(w)}</p>`).join('')}</div>`;
        }
        $('#route-details').innerHTML = `
            <div class="route-summary route-found">
                <h4>${escHtml(t('admRouteFoundTitle'))}</h4>
                <p>${t('admRouteSummaryMeta', route.totalDistance, estTime, route.path.length - 1, time)}</p>
            </div>
            ${warningHTML}
            <ol class="route-steps">${steps.map((s, i) => `
                <li class="route-step">
                    <span class="step-icon ${i === 0 ? 'step-start' : i === steps.length - 1 ? 'step-end' : ''}">${i === 0 ? 'A' : i === steps.length - 1 ? 'B' : i + 1}</span>
                    <div><div class="step-text">${s.icon} ${s.from} → ${s.to}</div><div class="step-meta">${s.detail} · ${s.distance} m</div></div>
                </li>`).join('')}</ol>`;
    }

    function showRouteNotFound(source, destination, constraints) {
        const reasons = [];
        if (constraints.stepFree) reasons.push(t('admStepFreeCond'));
        if (constraints.maxSlope < 15) reasons.push(t('admMaxSlopeCond', constraints.maxSlope));
        if (constraints.minWidth > 60) reasons.push(t('admMinWidthCond', constraints.minWidth));
        const sNm = localizedNode(source, NODES[source].name);
        const dNm = localizedNode(destination, NODES[destination].name);
        $('#route-details').innerHTML = `
            <div class="route-summary route-not-found">
                <h4>${escHtml(t('admNoRouteTitle'))}</h4>
                <p>${t('admNoRouteDetail', escHtml(sNm), escHtml(dNm), escHtml(reasons.join(', ')))}</p>
                <p style="margin-top:6px">${t('admNoRouteBarriers', activeBarriers.size)}</p>
            </div>`;
    }

    function showSafetyAlert() {
        $('#safety-alert-overlay').classList.remove('hidden');
        const blockedItems = $('#safety-blocked-items');
        blockedItems.innerHTML = '';
        for (const [edgeId, info] of activeBarriers) {
            const facility = FACILITIES.find(f => f.edgeId === edgeId);
            const edge = EDGES.find(e => e.id === edgeId);
            const name = facility ? `${facility.icon} ${localizedFacility(edgeId, facility.name)}` : (edge ? edge.label : edgeId);
            const v = getVerification(info.reportedAt);
            blockedItems.innerHTML += `
                <div class="safety-blocked-item">
                    <strong>${escHtml(name)}</strong> — ${escHtml(localizedReason(info.reason))} · ${getBarrierAge(info.reportedAt)}
                    <span class="re-badge ${v.status}" style="margin-left:auto">${escHtml(v.label)}</span>
                </div>`;
        }
    }

    // --- Report Barrier Screen ---
    function renderReportScreen() {
        const sel = $('#report-facility');
        const prev = sel.value;
        sel.innerHTML = FACILITIES.map(f => `<option value="${f.edgeId}">${f.icon} ${escHtml(localizedFacility(f.edgeId, f.name))} (${escHtml(localizedEdgeType(f.type))})</option>`).join('');
        // Also append general pathways for construction/obstacle reports
        const optGroup = document.createElement('optgroup');
        optGroup.label = t('admOtherPathsGroup');
        EDGES.filter(e => !FACILITIES.some(f => f.edgeId === e.id)).forEach(e => {
            const opt = document.createElement('option');
            opt.value = e.id;
            opt.textContent = `🛤️ ${e.id}: ${localizedEdgeLabel(e.id, e.label)} (${localizedNode(e.from, NODES[e.from]?.name)} ↔ ${localizedNode(e.to, NODES[e.to]?.name)})`;
            optGroup.appendChild(opt);
        });
        sel.appendChild(optGroup);
        if (prev) sel.value = prev;
        const reasonSel = $('#report-reason');
        if (reasonSel) {
            Array.from(reasonSel.options).forEach(opt => {
                opt.textContent = localizedReason(opt.value, opt.textContent);
            });
        }

        renderQuickToggles();
        renderReportHistory();
    }

    function renderQuickToggles() {
        const list = $('#quick-toggle-list');
        list.innerHTML = FACILITIES.map(f => {
            const isBlocked = activeBarriers.has(f.edgeId);
            return `<div class="qt-item ${isBlocked ? 'qt-blocked' : ''}">
                <label class="qt-toggle">
                    <input type="checkbox" data-edge-id="${f.edgeId}" ${isBlocked ? 'checked' : ''}>
                    <span class="slider"></span>
                </label>
                <span class="qt-name">${f.icon} ${escHtml(localizedFacility(f.edgeId, f.name))}</span>
                <span class="qt-status ${isBlocked ? 'qt-status-blocked' : ''}">${isBlocked ? '🔴 ' + escHtml(t('lblBlocked')) : '🟢 ' + escHtml(t('lblOk'))}</span>
            </div>`;
        }).join('');

        list.querySelectorAll('input[type="checkbox"]').forEach(cb => {
            cb.addEventListener('change', async () => {
                const eid = cb.dataset.edgeId;
                const fac = FACILITIES.find(f => f.edgeId === eid);
                if (cb.checked) {
                    await reportBarrier(eid, 'out-of-service', 'Quick Toggle');
                    showToast(t('admMarkedBlockedToast', fac ? localizedFacility(eid, fac.name) : eid), 'warning');
                } else {
                    await clearBarrier(eid);
                    showToast(t('admClearedNameToast', fac ? localizedFacility(eid, fac.name) : eid), 'success');
                }
                refreshAll();
            });
        });
    }

    function renderReportHistory() {
        const list = $('#report-history-list');
        if (reportHistory.length === 0) {
            list.innerHTML = `<p class="empty-state">${escHtml(t('admRepHistEmpty'))}</p>`;
            return;
        }
        list.innerHTML = reportHistory.map(r => {
            const scope = r.scope || 'wheelchair';
            const targetMap = scope === 'blind' ? blindBarriers : activeBarriers;
            const isActive = r.action === 'reported' && targetMap.has(r.edgeId);
            const v = isActive ? getVerification(r.reportedAt) : null;
            const fac = r.facility || { name: r.edgeId, icon: '🚧' };
            const scopeBadge = scope === 'blind' ? t('admScopeBlind') : t('admScopeWc');
            return `<div class="report-entry ${isActive ? 'active-report' : 'cleared-report'}">
                <span class="re-icon">${fac.icon}</span>
                <div class="re-info">
                    <div class="re-title">${escHtml(scopeBadge)} ${escHtml(localizedFacility(r.edgeId, fac.name))} — ${escHtml(r.action === 'reported' ? localizedReason(r.reason) : t('lblCleared'))}</div>
                    <div class="re-meta">${getBarrierAge(r.reportedAt)} · ${escHtml(t('byWord'))} ${escHtml(r.reportedBy)}${r.notes ? ' · "' + escHtml(r.notes) + '"' : ''}</div>
                </div>
                ${v ? `<span class="re-badge ${v.status}">${escHtml(v.label)}</span>` : ''}
                ${isActive ? `<button class="re-btn" data-clear-edge="${r.edgeId}" data-clear-scope="${scope}">${escHtml(t('btnClear'))}</button>` : ''}
            </div>`;
        }).join('');

        list.querySelectorAll('[data-clear-edge]').forEach(btn => {
            btn.addEventListener('click', async () => {
                await clearBarrier(btn.dataset.clearEdge, btn.dataset.clearScope || 'wheelchair');
                showToast(t('admBarrierClearedToast'), 'success');
                refreshAll();
            });
        });
    }

    // --- Infrastructure Dashboard ---
    function renderInfrastructure() {
        let operational = 0, blocked = 0, stale = 0;
        const tbody = $('#infra-table-body');
        tbody.innerHTML = FACILITIES.map(f => {
            const isBlocked = activeBarriers.has(f.edgeId);
            const info = activeBarriers.get(f.edgeId);
            const edge = EDGES.find(e => e.id === f.edgeId);
            if (isBlocked) {
                blocked++;
                const v = getVerification(info.reportedAt);
                if (v.status === 'stale') stale++;
                return `<tr class="row-blocked">
                    <td><strong>${f.icon} ${escHtml(localizedFacility(f.edgeId, f.name))}</strong></td>
                    <td>${escHtml(localizedEdgeType(f.type))}</td>
                    <td>${escHtml(localizedFacLoc(f.edgeId, f.location))}</td>
                    <td><span class="status-pill sp-blocked">● ${escHtml(t('lblBlocked'))}</span></td>
                    <td><span style="color:${v.color};font-weight:600">${escHtml(v.label)}</span></td>
                    <td style="font-family:var(--mono);font-size:0.78rem">${getBarrierAge(info.reportedAt)}</td>
                    <td>${escHtml(localizedReason(info.reason))}<br><small style="color:#94A3B8">${escHtml(t('byWord'))} ${escHtml(info.reportedBy)}</small></td>
                </tr>`;
            } else {
                operational++;
                return `<tr>
                    <td><strong>${f.icon} ${escHtml(localizedFacility(f.edgeId, f.name))}</strong></td>
                    <td>${escHtml(localizedEdgeType(f.type))}</td>
                    <td>${escHtml(localizedFacLoc(f.edgeId, f.location))}</td>
                    <td><span class="status-pill sp-ok">● ${escHtml(t('lblOk'))}</span></td>
                    <td style="color:#94A3B8">—</td>
                    <td style="color:#94A3B8">—</td>
                    <td>${edge ? escHtml(localizedEdgeLabel(edge.id, edge.label)) : '—'}</td>
                </tr>`;
            }
        }).join('');

        $('#infra-operational').textContent = operational;
        $('#infra-blocked').textContent = blocked;
        $('#infra-stale').textContent = stale;

        // Extended 24-segment maintenance table
        const typeFilter = $('#infra-type-filter') ? $('#infra-type-filter').value : 'all';
        const filteredEdges = typeFilter === 'all' ? EDGES : EDGES.filter(e => e.type === typeFilter);
        const allBody = $('#infra-all-edges-body');
        if (allBody) {
            allBody.innerHTML = filteredEdges.map(e => {
                const isBlocked = activeBarriers.has(e.id) || (e.status && e.status !== 'operational');
                const fromN = localizedNode(e.from, NODES[e.from]?.name || e.from);
                const toN = localizedNode(e.to, NODES[e.to]?.name || e.to);
                return `<tr class="${isBlocked ? 'row-blocked' : ''}">
                    <td><strong>${e.id}</strong><br><small>${escHtml(localizedEdgeLabel(e.id, e.label))}</small></td>
                    <td><span style="text-transform:uppercase; font-size:0.7rem; font-weight:700;">${escHtml(localizedEdgeType(e.type))}</span></td>
                    <td>${escHtml(fromN)} ↔ ${escHtml(toN)}</td>
                    <td style="font-family:var(--mono); font-size:0.76rem;">${e.distance}m · ${e.slope}% · ${e.width}cm</td>
                    <td>${escHtml(e.stepFree ? t('lblYes') : t('lblNoStairs'))}</td>
                    <td><span class="status-pill ${isBlocked ? 'sp-blocked' : 'sp-ok'}">${escHtml(isBlocked ? t('lblUnavailable') : t('lblOperational'))}</span></td>
                    <td style="max-width:220px; font-size:0.76rem; color:var(--text-secondary);">${escHtml(e.hazard_note || e.tactile_guidance || '—')}</td>
                    <td>
                        <button class="re-btn" data-toggle-edge="${e.id}">
                            ${escHtml(isBlocked ? t('admRestorePath') : t('admMarkUnavail'))}
                        </button>
                    </td>
                </tr>`;
            }).join('');

            allBody.querySelectorAll('[data-toggle-edge]').forEach(btn => {
                btn.addEventListener('click', async () => {
                    const eid = btn.dataset.toggleEdge;
                    try {
                        if (activeBarriers.has(eid)) {
                            await clearBarrier(eid);
                            showToast(t('admSegRestoredToast', eid), 'success');
                        } else {
                            await reportBarrier(eid, 'blocked', 'Infrastructure Console', 'Marked temporarily unavailable by administrator.');
                            showToast(t('admSegBlockedToast', eid), 'warning');
                        }
                        refreshAll();
                    } catch (err) {
                        handleApiError(err);
                    }
                });
            });
        }
    }

    // ============================================================
    // 4. LIVE OBSTACLE INTELLIGENCE (Blind + Crowd Observations)
    // ============================================================

    function populateEditModalChoices() {
        const catSel = $('#edit-obs-type');
        const segSel = $('#edit-obs-segment');
        if (catSel) {
            catSel.innerHTML = Shared.OBSTACLE_CATEGORIES.map(c => `<option value="${c.id}">${escHtml(localizedReason(c.id, c.label))}</option>`).join('') +
                `<option value="possible-clearance">${escHtml(t('admClearanceOpt'))}</option>`;
        }
        if (segSel) {
            segSel.innerHTML = `<option value="">${escHtml(t('admNoneGeneralCampus'))}</option>` +
                EDGES.map(e => `<option value="${e.id}">${e.id}: ${escHtml(localizedNode(e.from, NODES[e.from]?.name || e.from))} ↔ ${escHtml(localizedNode(e.to, NODES[e.to]?.name || e.to))} (${escHtml(localizedEdgeLabel(e.id, e.label))})</option>`).join('');
        }
    }

    async function patchObservation(obsId, body) {
        if (backendOnline) {
            const res = await Shared.apiRequest(`/api/observations/${encodeURIComponent(obsId)}`, {
                method: 'PATCH',
                body: JSON.stringify(body),
            });
            applyCampusPayload({ backendOnline: true, nodesMap: NODES, ...res.campus });
        } else {
            const list = Shared.readLocalObservations();
            const item = list.find(o => o.observation_id === obsId);
            if (item) {
                if (body.action === 'approve') {
                    item.verification_status = 'Verified';
                    item.route_blocked = item.route_segment_id ? 1 : 0;
                    if (item.route_segment_id) await reportBarrier(item.route_segment_id, item.obstacle_type, item.reported_by, item.description, 'blind');
                } else if (body.action === 'reject') {
                    item.verification_status = 'Rejected';
                    item.route_blocked = 0;
                    if (item.route_segment_id) await clearBarrier(item.route_segment_id, 'blind');
                } else if (body.action === 'resolve') {
                    item.verification_status = 'Resolved';
                    item.route_blocked = 0;
                    if (item.route_segment_id) await clearBarrier(item.route_segment_id, 'blind');
                } else if (body.action === 'block_route' && item.route_segment_id) {
                    item.verification_status = 'Verified';
                    item.route_blocked = 1;
                    await reportBarrier(item.route_segment_id, item.obstacle_type, item.reported_by, item.description, 'blind');
                } else if (body.action === 'unblock_route' && item.route_segment_id) {
                    item.route_blocked = 0;
                    await clearBarrier(item.route_segment_id, 'blind');
                }
                if (body.obstacleType) item.obstacle_type = body.obstacleType;
                if (body.location) item.location = body.location;
                if (body.description !== undefined) item.description = body.description;
                if (body.routeSegmentId !== undefined) item.route_segment_id = body.routeSegmentId;
                Shared.writeLocalObservations(list);
                Shared.writeBlindMemory(Shared.buildBlindMemoryFromObservations(list, Shared.readBlindMemory()));
            }
        }
        await syncCampusFromSource();
        refreshAll();
    }

    function formatExpiryRemaining(expiresAt) {
        if (!expiresAt) return '24h TTL';
        const diffMs = new Date(expiresAt).getTime() - Date.now();
        if (diffMs <= 0) return t('admExpired');
        const hrs = Math.floor(diffMs / 3600000);
        const mins = Math.floor((diffMs % 3600000) / 60000);
        return t('admExpiresIn', hrs, mins);
    }

    function renderWheelchairBarriersVerifyList() {
        const listEl = $('#wc-barriers-verify-list');
        if (!listEl) return;
        const rows = wheelchairBarriersList.length > 0
            ? wheelchairBarriersList
            : Array.from(activeBarriers.entries()).map(([edgeId, info]) => ({ edgeId, ...info }));

        if (!rows.length) {
            listEl.innerHTML = `<p class="empty-state">${escHtml(t('admWcQueueEmpty'))}</p>`;
            return;
        }
        listEl.innerHTML = rows.map(b => {
            const fac = FACILITIES.find(f => f.edgeId === b.edgeId);
            const title = b.locationLabel || (fac ? `${fac.icon} ${localizedFacility(b.edgeId, fac.name)}` : b.edgeId);
            const vStat = b.verificationStatus || 'pending';
            const pillClass = vStat === 'verified' ? 'pill-verified' : (vStat === 'rejected' ? 'pill-rejected' : 'pill-pending-verification');
            const imgHtml = b.imageReference
                ? `<img src="${escHtml(b.imageReference)}" class="intel-thumb" alt="Barrier evidence" data-zoom-img="${escHtml(b.imageReference)}">`
                : `<div class="intel-thumb-empty">${escHtml(t('admNoPhoto'))}</div>`;
            return `
                <article class="intel-card status-${vStat}" data-wc-barrier="${escHtml(b.barrierId || b.edgeId)}">
                    <div class="intel-thumb-wrap">${imgHtml}</div>
                    <div class="intel-body">
                        <div class="intel-head">
                            <div>
                                <span class="intel-source-tag src-user">${escHtml(t('admWcMapTag', b.edgeId))}</span>
                                <strong class="intel-cat">${escHtml(title)}</strong>
                            </div>
                            <span class="intel-status-pill ${pillClass}">${escHtml(localizedStatus(vStat))}</span>
                        </div>
                        <p class="intel-desc">${escHtml(localizedReason(b.reason))} ${b.notes ? '— ' + escHtml(b.notes) : ''}</p>
                        <div class="intel-meta-grid">
                            <span>👤 <strong>${escHtml(t('admMetaReporter'))}:</strong> ${escHtml(b.reportedBy || 'Wheelchair User')}</span>
                            <span>⏱️ <strong>${escHtml(t('admMetaTtl'))}:</strong> ${escHtml(formatExpiryRemaining(b.expiresAt))}</span>
                            <span>🔁 <strong>${escHtml(t('admMetaConfirms'))}:</strong> ${b.confirmedCount || 1}</span>
                        </div>
                        <div class="intel-actions">
                            ${b.barrierId && vStat !== 'verified' ? `<button class="btn-intel btn-approve" data-wc-action="verify" data-barrier-id="${escHtml(b.barrierId)}">${escHtml(t('admBtnVerifyBarrier'))}</button>` : ''}
                            ${b.barrierId && vStat === 'pending' ? `<button class="btn-intel btn-reject" data-wc-action="reject" data-barrier-id="${escHtml(b.barrierId)}">${escHtml(t('admBtnReject'))}</button>` : ''}
                            ${b.barrierId ? `<button class="btn-intel btn-edit" data-wc-confirm="${escHtml(b.barrierId)}">${escHtml(t('admBtnConfirm24'))}</button>` : ''}
                            ${b.barrierId
                                ? `<button class="btn-intel btn-resolve" data-wc-action="resolve" data-barrier-id="${escHtml(b.barrierId)}">${escHtml(t('admBtnResolveOpen'))}</button>`
                                : `<button class="btn-intel btn-resolve" data-wc-clear="${escHtml(b.edgeId)}">${escHtml(t('admBtnClearBarrier'))}</button>`}
                        </div>
                    </div>
                </article>`;
        }).join('');

        listEl.querySelectorAll('[data-wc-action]').forEach(btn => {
            btn.addEventListener('click', async () => {
                const bid = btn.dataset.barrierId;
                const action = btn.dataset.wcAction;
                try {
                    const res = await Shared.apiRequest(`/api/barriers/${encodeURIComponent(bid)}/verify`, {
                        method: 'PATCH',
                        body: JSON.stringify({ action }),
                    });
                    if (res.campus) applyCampusPayload({ backendOnline: true, nodesMap: NODES, ...res.campus });
                    else await syncCampusFromSource();
                    refreshAll();
                    showToast(t('admWcBarrierActionToast', bid, action), 'success');
                } catch (err) {
                    handleApiError(err);
                }
            });
        });

        listEl.querySelectorAll('[data-wc-confirm]').forEach(btn => {
            btn.addEventListener('click', async () => {
                try {
                    const res = await Shared.apiRequest(`/api/barriers/${encodeURIComponent(btn.dataset.wcConfirm)}/confirm`, { method: 'POST', body: '{}' });
                    if (res.campus) applyCampusPayload({ backendOnline: true, nodesMap: NODES, ...res.campus });
                    refreshAll();
                    showToast(t('admWcBarrierExtToast'), 'info');
                } catch (err) {
                    handleApiError(err);
                }
            });
        });

        listEl.querySelectorAll('[data-wc-clear]').forEach(btn => {
            btn.addEventListener('click', async () => {
                try {
                    await clearBarrier(btn.dataset.wcClear);
                    refreshAll();
                } catch (err) {
                    handleApiError(err);
                }
            });
        });

        listEl.querySelectorAll('[data-zoom-img]').forEach(img => {
            img.addEventListener('click', () => {
                $('#intel-full-img').src = img.dataset.zoomImg;
                $('#intel-image-modal').classList.remove('hidden');
            });
        });
    }

    function renderObstacleIntelligence() {
        renderWheelchairBarriersVerifyList();
        const allObs = observationsCache || [];
        const pendingWc = wheelchairBarriersList.filter(b => (b.verificationStatus || 'pending') === 'pending').length;
        const pendingCount = allObs.filter(o => o.verification_status === 'Pending Verification').length + pendingWc;
        const verifiedCount = allObs.filter(o => o.verification_status === 'Verified').length;
        const resolvedCount = allObs.filter(o => o.verification_status === 'Resolved').length;
        const rejectedCount = allObs.filter(o => o.verification_status === 'Rejected').length;
        const openAssist = (assistanceCache || []).filter(a => a.status === 'Open').length;

        $('#intel-pending').textContent = pendingCount;
        $('#intel-verified').textContent = verifiedCount;
        $('#intel-resolved').textContent = resolvedCount;
        $('#intel-rejected').textContent = rejectedCount;
        $('#intel-assist-open').textContent = openAssist;

        // Render Assistance Requests
        const assistEl = $('#intel-assistance-list');
        if (!assistanceCache || assistanceCache.length === 0) {
            assistEl.innerHTML = `<p class="empty-state">${escHtml(t('admAssistEmpty'))}</p>`;
        } else {
            assistEl.innerHTML = assistanceCache.slice(0, 6).map(a => `
                <div class="report-entry ${a.status === 'Open' ? 'active-report' : 'cleared-report'}">
                    <span class="re-icon">🆘</span>
                    <div class="re-info">
                        <div class="re-title">[${escHtml(a.module.toUpperCase())}] ${escHtml(a.location)} ${a.route_segment_id ? '(' + escHtml(a.route_segment_id) + ')' : ''}</div>
                        <div class="re-meta">${escHtml(a.reason)} · ${new Date(a.created_at).toLocaleString(localeTag())} · ${escHtml(t('admStatusWord'))} <strong>${escHtml(localizedStatus(a.status))}</strong></div>
                    </div>
                    ${a.status !== 'Resolved' ? `<button class="re-btn" data-resolve-assist="${a.request_id}">${escHtml(t('admBtnMarkHandled'))}</button>` : ''}
                </div>
            `).join('');

            assistEl.querySelectorAll('[data-resolve-assist]').forEach(btn => {
                btn.addEventListener('click', async () => {
                    if (backendOnline) {
                        try {
                            await Shared.apiRequest(`/api/assistance/${encodeURIComponent(btn.dataset.resolveAssist)}`, {
                                method: 'PATCH',
                                body: JSON.stringify({ status: 'Resolved', handledBy: 'Campus Security' }),
                            });
                            await syncCampusFromSource();
                            renderObstacleIntelligence();
                            showToast(t('admAssistResolvedToast'), 'success');
                        } catch (err) {
                            handleApiError(err);
                        }
                    }
                });
            });
        }

        // Filter Observations
        const filtered = allObs.filter(o => {
            if (intelStatusFilter !== 'ALL' && o.verification_status !== intelStatusFilter) return false;
            if (intelSourceFilter !== 'ALL' && o.source !== intelSourceFilter) return false;
            return true;
        });

        const container = $('#intel-observations-list');
        if (filtered.length === 0) {
            container.innerHTML = `<p class="empty-state">${escHtml(allObs.length === 0 ? t('admObsEmpty') : t('admObsFilteredEmpty'))}</p>`;
            return;
        }

        container.innerHTML = filtered.map(o => {
            const confPct = Math.round((o.confidence || 0) * 100);
            const segBlocked = o.route_segment_id && blindBarriers.has(o.route_segment_id);
            const statusSlug = (o.verification_status || 'Pending Verification').toLowerCase().replace(/\s+/g, '-');
            const segDisplay = o.route_segment_id
                ? `${o.route_segment_id} (${localizedNode(o.from_id, o.from_name || '')} ↔ ${localizedNode(o.to_id, o.to_name || '')} · ${localizedEdgeLabel(o.route_segment_id, o.edge_label || '')})`
                : t('admUnassignedSeg');
            const imgHTML = o.image_reference
                ? `<img src="${o.image_reference}" class="intel-thumb" alt="Captured obstacle" data-zoom-img="${o.image_reference}">`
                : `<div class="intel-thumb-empty">${escHtml(t('admNoPhoto'))}</div>`;

            return `
                <article class="intel-card status-${statusSlug}" data-obs-id="${o.observation_id}">
                    <div class="intel-thumb-wrap">${imgHTML}</div>
                    <div class="intel-body">
                        <div class="intel-head">
                            <div>
                                <span class="intel-source-tag ${o.source === 'AI Detection' ? 'src-ai' : 'src-user'}">
                                    ${escHtml(o.source === 'AI Detection' ? t('admAiDetTag') : t('admBlindRepTag'))}
                                </span>
                                <strong class="intel-cat">${escHtml(localizedReason(o.obstacle_type))}</strong>
                                ${o.duplicate_count > 1 ? `<span class="intel-dup-tag">${escHtml(t('admMergedTag', o.duplicate_count))}</span>` : ''}
                                ${o.change_type === 'disappeared_obstacle' ? `<span class="intel-dup-tag">${escHtml(t('admClearanceTag'))}</span>` : ''}
                            </div>
                            <span class="intel-status-pill pill-${statusSlug}">${escHtml(localizedStatus(o.verification_status))}</span>
                        </div>
                        <p class="intel-desc">${escHtml(o.description || t('admNoDesc'))}</p>
                        <div class="intel-meta-grid">
                            <span>📍 <strong>${escHtml(t('admMetaLocation'))}:</strong> ${escHtml(o.location || t('admUnknownLoc'))}</span>
                            <span>🛤️ <strong>${escHtml(t('admMetaSegment'))}:</strong> ${escHtml(segDisplay)} ${segBlocked ? escHtml(t('admBlindBlockedTag')) : ''}</span>
                            <span>📊 <strong>${escHtml(t('admMetaConfidence'))}:</strong> ${confPct}%</span>
                            <span>👤 <strong>${escHtml(t('admMetaReporter'))}:</strong> ${escHtml(o.reported_by)}</span>
                            <span>🕒 <strong>${escHtml(t('admMetaCreated'))}:</strong> ${new Date(o.created_at).toLocaleString(localeTag())}</span>
                            ${o.verified_by ? `<span>🛡️ <strong>${escHtml(t('admMetaReviewedBy'))}:</strong> ${escHtml(o.verified_by)}</span>` : ''}
                        </div>
                        <div class="intel-actions">
                            ${o.verification_status !== 'Verified' ? `<button class="btn-intel btn-approve" data-intel-action="approve" data-obs="${o.observation_id}">${escHtml(t('admBtnApproveRep'))}</button>` : ''}
                            ${o.verification_status === 'Pending Verification' ? `<button class="btn-intel btn-reject" data-intel-action="reject" data-obs="${o.observation_id}">${escHtml(t('admBtnRejectRep'))}</button>` : ''}
                            ${o.verification_status !== 'Resolved' && o.verification_status !== 'Rejected' ? `<button class="btn-intel btn-resolve" data-intel-action="resolve" data-obs="${o.observation_id}">${escHtml(t('admBtnMarkResolved'))}</button>` : ''}
                            <button class="btn-intel btn-edit" data-intel-edit="${o.observation_id}">${escHtml(t('admBtnUpdateInfo'))}</button>
                            ${o.route_segment_id ? (
                                segBlocked
                                    ? `<button class="btn-intel btn-unblock" data-intel-action="unblock_route" data-obs="${o.observation_id}">${escHtml(t('admBtnRestoreBlind', o.route_segment_id))}</button>`
                                    : `<button class="btn-intel btn-block-route" data-intel-action="block_route" data-obs="${o.observation_id}">${escHtml(t('admBtnBlockBlind'))}</button>`
                            ) : ''}
                        </div>
                    </div>
                </article>`;
        }).join('');

        container.querySelectorAll('[data-intel-action]').forEach(btn => {
            btn.addEventListener('click', async () => {
                const action = btn.dataset.intelAction;
                const obsId = btn.dataset.obs;
                try {
                    await patchObservation(obsId, { action, verifiedBy: 'Campus Admin' });
                    showToast(t('admObsActionToast', action, obsId), 'success');
                } catch (err) {
                    handleApiError(err);
                }
            });
        });

        container.querySelectorAll('[data-intel-edit]').forEach(btn => {
            btn.addEventListener('click', () => {
                const obs = observationsCache.find(o => o.observation_id === btn.dataset.intelEdit);
                if (!obs) return;
                populateEditModalChoices();
                $('#edit-obs-id').value = obs.observation_id;
                $('#edit-obs-type').value = obs.obstacle_type;
                $('#edit-obs-segment').value = obs.route_segment_id || '';
                $('#edit-obs-location').value = obs.location || '';
                $('#edit-obs-desc').value = obs.description || '';
                $('#intel-edit-modal').classList.remove('hidden');
            });
        });

        container.querySelectorAll('[data-zoom-img]').forEach(img => {
            img.addEventListener('click', () => {
                $('#intel-full-img').src = img.dataset.zoomImg;
                $('#intel-image-modal').classList.remove('hidden');
            });
        });
    }

    // ============================================================
    // 4B. 5-BUILDING SUGAMYA BHARAT AUDIT (R3)
    // ============================================================

    async function renderBuildingAudit() {
        if (backendOnline) {
            try {
                const res = await Shared.apiRequest('/api/buildings');
                if (Array.isArray(res.buildings) && res.buildings.length > 0) buildingsCache = res.buildings;
            } catch (e) {}
        }
        const grid = $('#audit-buildings-grid');
        if (!grid) return;
        if (!buildingsCache.some(b => (b.id || b.building_id) === selectedBuildingId) && buildingsCache[0]) {
            selectedBuildingId = buildingsCache[0].id || buildingsCache[0].building_id;
        }

        grid.innerHTML = buildingsCache.map(b => {
            const bid = b.id || b.building_id;
            const active = bid === selectedBuildingId;
            const score = typeof b.score === 'number' ? b.score : 100;
            const scoreClass = score >= 85 ? 'sp-ok' : (score >= 65 ? 'sp-aging' : 'sp-blocked');
            return `
                <button type="button" class="audit-bldg-card ${active ? 'active' : ''}" data-audit-bldg="${escHtml(bid)}">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
                        <strong>${escHtml(localizedBuilding(bid, b.name))}</strong>
                        <span class="status-pill ${scoreClass}">${score}% (${escHtml(b.grade || 'A')})</span>
                    </div>
                    <small>${escHtml(t('admBldgCardMeta', localizedBuildingDesc(bid, b.description || b.zone || ''), b.passCount || 0, b.partialCount || 0))}</small>
                </button>`;
        }).join('');

        grid.querySelectorAll('[data-audit-bldg]').forEach(btn => {
            btn.addEventListener('click', () => {
                selectedBuildingId = btn.dataset.auditBldg;
                renderBuildingAudit();
            });
        });

        const selected = buildingsCache.find(b => (b.id || b.building_id) === selectedBuildingId) || buildingsCache[0];
        if (!selected) return;
        const selectedId = selected.id || selected.building_id;
        const titleEl = $('#audit-selected-bldg-title');
        const scoreEl = $('#audit-selected-bldg-score');
        if (titleEl) titleEl.textContent = t('admBldgChecklistHeading', localizedBuilding(selectedId, selected.name));
        if (scoreEl) scoreEl.textContent = t('admAuditScoreLbl', selected.score, selected.grade || 'A');

        const tbody = $('#audit-checklist-tbody');
        if (!tbody) return;
        const items = selected.checklist || [];
        if (!items.length) {
            tbody.innerHTML = `<tr><td colspan="5" class="empty-state">${escHtml(t('admAuditOffline'))}</td></tr>`;
            return;
        }
        tbody.innerHTML = items.map(it => {
            const pill = it.status === 'pass' ? 'sp-ok' : (it.status === 'partial' ? 'sp-aging' : 'sp-blocked');
            return `<tr>
                <td><strong>#${it.item_number}</strong></td>
                <td><strong>${escHtml(localizedAuditTitle(it.item_number, it.title || it.item_label || ''))}</strong><br><small style="color:var(--text-secondary);">${escHtml(localizedAuditCriterion(it.item_number, it.criterion || ''))}</small></td>
                <td><span class="status-pill ${pill}">${escHtml(localizedStatus(it.status))}</span></td>
                <td style="font-size:0.78rem;color:var(--text-secondary);">${escHtml(it.audited_by || it.inspector || '—')}<br><small>${it.updated_at ? new Date(it.updated_at).toLocaleString(localeTag()) : ''}</small></td>
                <td>
                    <div style="display:flex;gap:4px;flex-wrap:wrap;">
                        <button type="button" class="re-btn ${it.status === 'pass' ? 'active' : ''}" data-audit-set="${it.item_number}:pass">${escHtml(t('admBtnPass'))}</button>
                        <button type="button" class="re-btn ${it.status === 'partial' ? 'active' : ''}" data-audit-set="${it.item_number}:partial">${escHtml(t('admBtnPartial'))}</button>
                        <button type="button" class="re-btn ${it.status === 'fail' ? 'active' : ''}" data-audit-set="${it.item_number}:fail">${escHtml(t('admBtnFail'))}</button>
                    </div>
                </td>
            </tr>`;
        }).join('');

        tbody.querySelectorAll('[data-audit-set]').forEach(btn => {
            btn.addEventListener('click', async () => {
                const [itemNum, status] = btn.dataset.auditSet.split(':');
                try {
                    const res = await Shared.apiRequest(`/api/buildings/${encodeURIComponent(selectedId)}/audit/${itemNum}`, {
                        method: 'PUT',
                        body: JSON.stringify({ status }),
                    });
                    if (Array.isArray(res.buildings)) buildingsCache = res.buildings;
                    renderBuildingAudit();
                    showToast(t('admAuditUpdatedToast', localizedBuilding(selectedId, selected.name), itemNum, localizedStatus(status)), 'success');
                } catch (err) {
                    handleApiError(err);
                }
            });
        });
    }

    async function exportAuditPdf() {
        try {
            const headers = {};
            const tok = Shared.getAuthToken ? Shared.getAuthToken() : null;
            if (tok) headers.Authorization = `Bearer ${tok}`;
            const resp = await fetch('/api/audit-report.pdf', { headers });
            if (!resp.ok) {
                let detail = `HTTP ${resp.status}`;
                try { const j = await resp.json(); detail = j.error || j.detail || detail; } catch (e) {}
                const err = new Error(detail);
                err.status = resp.status;
                throw err;
            }
            const blob = await resp.blob();
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `AccessRoute_Audit_${new Date().toISOString().slice(0, 10)}.pdf`;
            document.body.appendChild(a);
            a.click();
            a.remove();
            setTimeout(() => URL.revokeObjectURL(url), 1000);
            showToast(t('admPdfDoneToast'), 'success');
        } catch (err) {
            handleApiError(err, t('admPdfErrMsg'));
        }
    }

    // ============================================================
    // 4C. ROUTE USAGE ANALYTICS (R3)
    // ============================================================

    function renderBarRows(container, rows, labelKey, valKey, color = '#2563EB') {
        if (!container) return;
        if (!rows || !rows.length) {
            container.innerHTML = `<p class="empty-state">${escHtml(t('admAnaEmpty'))}</p>`;
            return;
        }
        const maxVal = Math.max(1, ...rows.map(r => Number(r[valKey] || 0)));
        container.innerHTML = rows.map(r => {
            const val = Number(r[valKey] || 0);
            const pct = Math.max(4, Math.round((val / maxVal) * 100));
            return `<div class="ana-bar-row">
                <div class="ana-bar-head"><span>${escHtml(r[labelKey])}</span><strong>${val}</strong></div>
                <div class="ana-bar-track"><div class="ana-bar-fill" style="width:${pct}%;background:${color};"></div></div>
            </div>`;
        }).join('');
    }

    async function renderAnalytics() {
        const notice = $('#analytics-role-notice');
        if (notice) notice.classList.add('hidden');
        try {
            const res = await Shared.apiRequest('/api/analytics');
            analyticsCache = res.analytics;
        } catch (err) {
            if (notice) {
                notice.textContent = err.status === 401
                    ? t('admAnaNeedAuth')
                    : t('admAnaRestricted', err.status || 'Error', err.message);
                notice.classList.remove('hidden');
            }
            if (err.status !== 401 && err.status !== 403) return;
            return;
        }
        const a = analyticsCache || {};
        if ($('#ana-total-trips')) $('#ana-total-trips').textContent = a.totalRoutedTrips || 0;
        if ($('#ana-avg-dist')) $('#ana-avg-dist').textContent = `${a.averageDistanceMeters || 0} m`;
        if ($('#ana-lift-trips')) $('#ana-lift-trips').textContent = a.liftAssistedTrips || 0;
        if ($('#ana-avg-score')) $('#ana-avg-score').textContent = `${a.averageBuildingScore || 0}%`;

        const pathRows = (a.topPaths || []).map(p => ({
            routeLabel: `${localizedNode(p.source, p.sourceName || p.source)} → ${localizedNode(p.destination, p.destinationName || p.destination)} (${p.avgDistance}m)`,
            trips: p.tripCount ?? p.trips ?? 0,
        }));
        renderBarRows($('#analytics-top-paths'), pathRows, 'routeLabel', 'trips', '#2563EB');
        renderBarRows($('#analytics-profiles'), a.byProfile || [], 'profile', 'count', '#0D9488');
        renderBarRows($('#analytics-barriers'), (a.topBarrierReasons || []).map(r => ({ ...r, reasonLabel: localizedReason(r.reason) })), 'reasonLabel', 'count', '#EA580C');
    }

    // ============================================================
    // 4D. ADMIN SECURITY & AUDIT LOG (R4)
    // ============================================================

    async function renderSecurityAudit() {
        const banner = $('#security-403-banner');
        const tbody = $('#audit-logs-tbody');
        if (banner) banner.classList.add('hidden');
        const roleFilter = $('#audit-role-filter') ? $('#audit-role-filter').value : '';
        const actionFilter = $('#audit-action-filter') ? $('#audit-action-filter').value.trim() : '';
        const qs = new URLSearchParams({ limit: '100' });
        if (roleFilter) qs.set('role', roleFilter);
        if (actionFilter) qs.set('action', actionFilter);

        try {
            const res = await Shared.apiRequest(`/api/audit-logs?${qs.toString()}`);
            auditLogsCache = res.auditLogs || [];
            if (tbody) {
                if (!auditLogsCache.length) {
                    tbody.innerHTML = `<tr><td colspan="8" class="empty-state">${escHtml(t('admAuditNoRows'))}</td></tr>`;
                } else {
                    tbody.innerHTML = auditLogsCache.map(row => {
                        const ok = Number(row.status_code || 200) < 400;
                        const targetStr = [row.target_type, row.target_id].filter(Boolean).join(':') || '—';
                        return `<tr>
                        <td style="font-family:var(--mono);font-size:0.75rem;">${escHtml(row.created_at)}</td>
                        <td><strong>${escHtml(row.username || row.actor_username || 'anonymous')}</strong></td>
                        <td><span class="status-pill sp-ok">${escHtml(row.role || row.actor_role || '')}</span></td>
                        <td><code>${escHtml(row.action)}</code></td>
                        <td>${escHtml(targetStr)}</td>
                        <td><span class="status-pill ${ok ? 'sp-ok' : 'sp-blocked'}">${escHtml(ok ? 'HTTP ' + (row.status_code || 200) : t('admHttpDenied', row.status_code))}</span></td>
                        <td style="font-family:var(--mono);font-size:0.75rem;">${escHtml(row.ip_masked || 'masked')}</td>
                        <td style="font-size:0.76rem;color:var(--text-secondary);">${escHtml(row.details || '')}</td>
                    </tr>`;
                    }).join('');
                }
            }
        } catch (err) {
            if (banner) {
                banner.textContent = err.status === 403
                    ? t('admAudit403')
                    : t('admAudit401', err.status || 401);
                banner.classList.remove('hidden');
            }
            if (tbody) {
                tbody.innerHTML = `<tr><td colspan="8" class="empty-state">${escHtml(t('admAccessDeniedCode', err.status || 401))}</td></tr>`;
            }
        }
    }

    // ============================================================
    // 5. TOAST NOTIFICATIONS & DEMO SCENARIOS
    // ============================================================

    function showToast(message, type, duration) {
        const container = $('#toast-container');
        const toast = document.createElement('div');
        toast.className = `toast toast-${type || 'info'}`;
        const icons = { success: '✅', warning: '⚠️', danger: '🚫', info: 'ℹ️' };
        toast.innerHTML = `<span class="toast-icon">${icons[type] || 'ℹ️'}</span><span class="toast-msg">${message}</span>`;
        container.appendChild(toast);
        setTimeout(() => {
            toast.classList.add('removing');
            setTimeout(() => toast.remove(), 300);
        }, duration || 3500);
    }

    async function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

    async function runScenario1() {
        try {
            if (backendOnline) {
                const res = await Shared.apiRequest('/api/demo/1', { method: 'POST' });
                applyCampusPayload({ backendOnline: true, nodesMap: NODES, ...res.campus });
            } else {
                activeBarriers.clear();
                reportHistory = [];
                Shared.writeLocalBarriers(activeBarriers);
            }
            showToast(t('admDemo1Toast'), 'info', 4000);
            await sleep(300);
            applyProfile('manual');
            navigateTo('route-planner');
            $('#source').value = 'main-gate';
            $('#destination').value = 'seminar-hall';
            refreshAll();
            findRoute();
            showToast(t('admDemo1Done'), 'success', 4000);
        } catch (err) { handleApiError(err); }
    }

    async function runScenario2() {
        try {
            showToast(t('admDemo2Toast'), 'warning', 4000);
            if (backendOnline) {
                const res = await Shared.apiRequest('/api/demo/2', { method: 'POST' });
                applyCampusPayload({ backendOnline: true, nodesMap: NODES, ...res.campus });
            } else {
                activeBarriers.clear();
                reportHistory = [];
                await reportBarrier('e12', 'out-of-service', 'Facilities Manager', 'Lift motor failure. Repair team called.');
            }
            applyProfile('manual');
            navigateTo('route-planner');
            $('#source').value = 'main-gate';
            $('#destination').value = 'seminar-hall';
            refreshAll();
            findRoute();
            showToast(t('admDemo2Done'), 'warning', 5000);
        } catch (err) { handleApiError(err); }
    }

    async function runScenario3() {
        try {
            showToast(t('admDemo3Toast'), 'danger', 4000);
            if (backendOnline) {
                const res = await Shared.apiRequest('/api/demo/3', { method: 'POST' });
                applyCampusPayload({ backendOnline: true, nodesMap: NODES, ...res.campus });
            } else {
                activeBarriers.clear();
                reportHistory = [];
                await reportBarrier('e12', 'out-of-service', 'Facilities Manager', 'Lift motor failure.');
                await reportBarrier('e14', 'construction', 'Campus Admin', 'Drainage repair in progress.');
            }
            applyProfile('manual');
            navigateTo('route-planner');
            $('#source').value = 'main-gate';
            $('#destination').value = 'seminar-hall';
            refreshAll();
            findRoute();
            showToast(t('admDemo3Done'), 'danger', 6000);
        } catch (err) { handleApiError(err); }
    }

    // ============================================================
    // 6. GLOBAL REFRESH & HELPERS
    // ============================================================

    function refreshMap() {
        Shared.renderCampusSVG($('#campus-map'), {
            nodesMap: NODES,
            edgesList: EDGES,
            activeBarriersMap: activeBarriers,
            currentRoute,
            sourceId: $('#source') ? $('#source').value : null,
            destId: $('#destination') ? $('#destination').value : null,
            activeFloor,
            verifiedHazards: VERIFIED_HAZARDS,
        });
    }

    function refreshAll() {
        refreshMap();
        updateQuickStats();
        if (currentScreen === 'dashboard') renderDashboard();
        if (currentScreen === 'report-barrier') renderReportScreen();
        if (currentScreen === 'infrastructure') renderInfrastructure();
        if (currentScreen === 'building-audit') renderBuildingAudit();
        if (currentScreen === 'obstacle-intelligence') renderObstacleIntelligence();
        if (currentScreen === 'analytics') renderAnalytics();
        if (currentScreen === 'security-audit') renderSecurityAudit();
        if (currentScreen === 'map-editor') renderMapEditor();
    }

    function updateQuickStats() {
        const bc = activeBarriers.size;
        const ok = Math.max(0, FACILITIES.length - FACILITIES.filter(f => activeBarriers.has(f.edgeId)).length);
        $('#qs-barriers').textContent = bc;
        $('#qs-facilities').textContent = `${ok}/${FACILITIES.length}`;
        $('#qs-dot-barriers').className = bc > 0 ? 'qs-dot qs-red' : 'qs-dot qs-green';
        $('#qs-dot-facilities').className = ok === FACILITIES.length ? 'qs-dot qs-green' : (ok > FACILITIES.length / 2 ? 'qs-dot qs-yellow' : 'qs-dot qs-red');
    }

    function applyProfile(name) {
        currentProfile = name;
        const p = PROFILES[name];
        $$('.profile-btn').forEach(b => b.classList.toggle('active', b.dataset.profile === name));
        $('#chk-step-free').checked = p.stepFree;
        $('#slider-slope').value = p.maxSlope;
        $('#val-slope').textContent = p.maxSlope + '%';
        $('#slider-width').value = p.minWidth;
        $('#val-width').textContent = p.minWidth + ' cm';
    }

    // ============================================================
    // 7. INITIALIZATION
    // ============================================================

    async function init() {
        await Shared.checkBackend();
        try {
            const me = await Shared.apiRequest('/api/auth/me');
            adminNeedsSetup = Boolean(me && me.adminNeedsSetup);
            if (me && me.authenticated && me.user) {
                mapAuthUser = me.user;
            } else {
                mapAuthUser = null;
                if (Shared.clearAuthSession) Shared.clearAuthSession();
            }
        } catch (e) {
            mapAuthUser = null;
        }
        updateMapLockUI();
        await syncCampusFromSource();
        populateDropdowns();
        applyProfile('manual');
        connectStaffWebSocket();
        if (I18n) {
            I18n.applyDomTranslations(document, currentLang());
            $$('.lang-btn').forEach(b => b.classList.toggle('active', b.dataset.lang === currentLang()));
        }
        refreshAll();

        // Language switch buttons
        $$('.lang-btn').forEach(btn => {
            btn.addEventListener('click', () => applyPageLanguage(btn.dataset.lang));
        });

        // Mobile sidebar drawer (360px phone viewports)
        const mobMenu = $('#btn-mobile-menu');
        const sidebar = $('#admin-sidebar');
        const backdrop = $('#sidebar-backdrop');
        if (mobMenu && sidebar) {
            mobMenu.addEventListener('click', () => {
                sidebar.classList.toggle('open');
                if (backdrop) backdrop.classList.toggle('hidden', !sidebar.classList.contains('open'));
            });
        }
        if (backdrop && sidebar) {
            backdrop.addEventListener('click', () => {
                sidebar.classList.remove('open');
                backdrop.classList.add('hidden');
            });
        }

        // Audit PDF, Analytics & Security Log bindings
        if ($('#btn-export-pdf')) $('#btn-export-pdf').addEventListener('click', exportAuditPdf);
        if ($('#btn-export-pdf-dash')) $('#btn-export-pdf-dash').addEventListener('click', exportAuditPdf);
        if ($('#btn-analytics-refresh')) $('#btn-analytics-refresh').addEventListener('click', renderAnalytics);
        if ($('#btn-audit-refresh')) $('#btn-audit-refresh').addEventListener('click', renderSecurityAudit);
        if ($('#audit-role-filter')) $('#audit-role-filter').addEventListener('change', renderSecurityAudit);
        if ($('#audit-action-filter')) $('#audit-action-filter').addEventListener('input', renderSecurityAudit);
        if ($('#btn-adm-speak-route')) $('#btn-adm-speak-route').addEventListener('click', speakCurrentAdminRoute);

        $$('.nav-item[data-screen]').forEach(item => {
            item.addEventListener('click', () => navigateTo(item.dataset.screen));
        });

        const openIntelBtn = $('#dash-open-intel');
        if (openIntelBtn) openIntelBtn.addEventListener('click', () => navigateTo('obstacle-intelligence'));

        $('#demo-scenario-1').addEventListener('click', runScenario1);
        $('#demo-scenario-2').addEventListener('click', runScenario2);
        $('#demo-scenario-3').addEventListener('click', runScenario3);

        $('#btn-find-route').addEventListener('click', findRoute);
        $('#btn-swap').addEventListener('click', () => {
            const s = $('#source'), d = $('#destination');
            [s.value, d.value] = [d.value, s.value];
            refreshMap();
            if (currentRoute) findRoute();
        });

        $('#source').addEventListener('change', () => { refreshMap(); if (currentRoute) findRoute(); });
        $('#destination').addEventListener('change', () => { refreshMap(); if (currentRoute) findRoute(); });

        $$('.profile-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                applyProfile(btn.dataset.profile);
                if (currentRoute) findRoute();
            });
        });

        $('#slider-slope').addEventListener('input', e => { $('#val-slope').textContent = e.target.value + '%'; });
        $('#slider-slope').addEventListener('change', () => {
            currentProfile = 'custom';
            $$('.profile-btn').forEach(b => b.classList.toggle('active', b.dataset.profile === 'custom'));
            if (currentRoute) findRoute();
        });
        $('#slider-width').addEventListener('input', e => { $('#val-width').textContent = e.target.value + ' cm'; });
        $('#slider-width').addEventListener('change', () => {
            currentProfile = 'custom';
            $$('.profile-btn').forEach(b => b.classList.toggle('active', b.dataset.profile === 'custom'));
            if (currentRoute) findRoute();
        });
        $('#chk-step-free').addEventListener('change', () => { if (currentRoute) findRoute(); });

        $$('#screen-route-planner .floor-tab').forEach(tab => {
            tab.addEventListener('click', () => {
                $$('#screen-route-planner .floor-tab').forEach(t => t.classList.remove('active'));
                tab.classList.add('active');
                activeFloor = tab.dataset.floor;
                refreshMap();
            });
        });

        $('#btn-submit-report').addEventListener('click', async () => {
            const targetScope = ($('#report-target-map') && $('#report-target-map').value) || 'wheelchair';
            const edgeId = $('#report-facility').value;
            const reason = $('#report-reason').value;
            const reporter = $('#report-reporter').value || 'Campus Admin';
            const notes = $('#report-notes').value;
            const targetMap = targetScope === 'blind' ? blindBarriers : activeBarriers;

            if (targetMap.has(edgeId)) {
                showToast(t('admAlreadyBlockedToast', targetScope === 'blind' ? t('admScopeBlind') : t('admScopeWc')), 'warning');
                return;
            }
            try {
                await reportBarrier(edgeId, reason, reporter, notes, targetScope);
                const fac = FACILITIES.find(f => f.edgeId === edgeId);
                showToast(t('admBarrierReportedToast', targetScope === 'blind' ? t('admScopeBlind') : t('admScopeWc'), fac ? localizedFacility(edgeId, fac.name) : edgeId), 'danger');
                $('#report-notes').value = '';
                refreshAll();
            } catch (err) {
                handleApiError(err);
            }
        });

        $('#safety-close-btn').addEventListener('click', () => $('#safety-alert-overlay').classList.add('hidden'));
        $('#safety-adjust-btn').addEventListener('click', () => {
            $('#safety-alert-overlay').classList.add('hidden');
            navigateTo('route-planner');
        });

        $('#campus-map').addEventListener('click', e => {
            const target = e.target.closest('[data-node-id]');
            if (!target) return;
            const nodeId = target.getAttribute('data-node-id');
            if (!nodeId || !NODES[nodeId] || NODES[nodeId].type === 'junction') return;
            const src = $('#source'), dst = $('#destination');
            if (!src.value || (src.value && dst.value && src.value !== nodeId)) src.value = nodeId;
            else dst.value = nodeId;
            refreshMap();
            if (currentRoute) findRoute();
        });

        // Extended Infrastructure Filter
        const infraFilter = $('#infra-type-filter');
        if (infraFilter) infraFilter.addEventListener('change', renderInfrastructure);

        // Live Obstacle Intelligence Controls
        $$('#intel-status-tabs .floor-tab').forEach(tab => {
            tab.addEventListener('click', () => {
                $$('#intel-status-tabs .floor-tab').forEach(t => t.classList.remove('active'));
                tab.classList.add('active');
                intelStatusFilter = tab.dataset.intelStatus;
                renderObstacleIntelligence();
            });
        });
        const srcFilter = $('#intel-source-filter');
        if (srcFilter) {
            srcFilter.addEventListener('change', () => {
                intelSourceFilter = srcFilter.value;
                renderObstacleIntelligence();
            });
        }
        const refreshIntelBtn = $('#btn-intel-refresh');
        if (refreshIntelBtn) {
            refreshIntelBtn.addEventListener('click', async () => {
                await syncCampusFromSource();
                refreshAll();
                showToast(t('admIntelRefreshedToast'), 'info');
            });
        }

        // Observation Edit Modal
        $('#edit-obs-cancel').addEventListener('click', () => $('#intel-edit-modal').classList.add('hidden'));
        $('#edit-obs-save').addEventListener('click', async () => {
            const obsId = $('#edit-obs-id').value;
            try {
                await patchObservation(obsId, {
                    action: 'update',
                    obstacleType: $('#edit-obs-type').value,
                    routeSegmentId: $('#edit-obs-segment').value,
                    location: $('#edit-obs-location').value,
                    description: $('#edit-obs-desc').value,
                });
                $('#intel-edit-modal').classList.add('hidden');
                showToast(t('admObsUpdatedToast', obsId), 'success');
            } catch (err) {
                handleApiError(err);
            }
        });

        $('#intel-img-close').addEventListener('click', () => $('#intel-image-modal').classList.add('hidden'));

        // ============================================================
        // INTERACTIVE CAMPUS MAP EDITOR
        // ============================================================
        let edActiveFloor = 'both';
        let edDraggingId = null;

        function svgCoordsFromEvent(svg, ev) {
            const pt = svg.createSVGPoint();
            pt.x = ev.clientX;
            pt.y = ev.clientY;
            const ctm = svg.getScreenCTM();
            if (!ctm) return { x: 200, y: 200 };
            const p = pt.matrixTransform(ctm.inverse());
            return {
                x: Math.round(Math.max(20, Math.min(1100, p.x))),
                y: Math.round(Math.max(55, Math.min(685, p.y))),
            };
        }

        function refreshEditorDropdowns() {
            const fSel = $('#ed-edge-from'), tSel = $('#ed-edge-to');
            if (!fSel || !tSel) return;
            const pf = fSel.value, pt = tSel.value;
            const opts = Object.entries(NODES)
                .sort((a, b) => a[1].name.localeCompare(b[1].name))
                .map(([id, n]) => `<option value="${id}">${n.emoji || '📍'} ${n.name} (${id})</option>`)
                .join('');
            fSel.innerHTML = opts;
            tSel.innerHTML = opts;
            if (pf && NODES[pf]) fSel.value = pf;
            if (pt && NODES[pt]) tSel.value = pt;
            const nextEdgeInput = $('#ed-edge-id');
            if (nextEdgeInput && !nextEdgeInput.value) {
                nextEdgeInput.value = `e${EDGES.length + 1}`;
            }
        }

        window.renderMapEditor = function renderMapEditor() {
            const svg = $('#editor-campus-map');
            if (!svg) return;
            Shared.renderCampusSVG(svg, {
                nodesMap: NODES,
                edgesList: EDGES,
                activeBarriersMap: activeBarriers,
                currentRoute: null,
                sourceId: $('#ed-edge-from') ? $('#ed-edge-from').value : null,
                destId: $('#ed-edge-to') ? $('#ed-edge-to').value : null,
                activeFloor: edActiveFloor,
                verifiedHazards: [],
            });
            refreshEditorDropdowns();
            refreshEditorMapSelect();
            updateMapLockUI();
        };

        // Unlock Modal Tabs & Handlers
        $$('.unlock-tab').forEach(tab => {
            tab.addEventListener('click', () => {
                $$('.unlock-tab').forEach(t => {
                    t.classList.remove('active');
                    t.setAttribute('aria-selected', 'false');
                });
                tab.classList.add('active');
                tab.setAttribute('aria-selected', 'true');
                const mode = tab.dataset.unlockTab;
                if ($('#map-unlock-login-form')) $('#map-unlock-login-form').classList.toggle('hidden', mode !== 'login');
                if ($('#map-unlock-key-form')) $('#map-unlock-key-form').classList.toggle('hidden', mode !== 'key');
                if ($('#map-unlock-error')) $('#map-unlock-error').classList.add('hidden');
            });
        });
        if ($('#map-unlock-cancel')) {
            $('#map-unlock-cancel').addEventListener('click', () => {
                pendingMapAction = null;
                $('#map-unlock-modal').classList.add('hidden');
            });
        }
        async function finishUnlock(res) {
            if (typeof res.adminNeedsSetup === 'boolean') {
                adminNeedsSetup = res.adminNeedsSetup;
            }
            if (res.token && res.user && Shared.setAuthSession) {
                Shared.setAuthSession(res.token, res.user);
            }
            mapAuthUser = res.user;
            updateMapLockUI();
            if (isAdminPasswordSession() && mapAuthUser.mustChangePassword) {
                const pwEl = $('#unlock-password');
                if (pwEl) pwEl.value = '';
                showToast('🔓 Signed in as Admin — please create your new password now.', 'info');
                if ($('#cp-current-password')) {
                    try { $('#cp-current-password').focus(); } catch (e) {}
                }
                return;
            }
            $('#map-unlock-modal').classList.add('hidden');
            showToast(
                mapAuthUser.authMethod === 'security_key'
                    ? '🔓 Unlocked via Security Key'
                    : `🔓 Unlocked as ${mapAuthUser.displayName || mapAuthUser.username}`,
                'success'
            );
            const cb = pendingMapAction;
            pendingMapAction = null;
            if (typeof cb === 'function') cb();
        }
        if ($('#map-unlock-signout')) {
            $('#map-unlock-signout').addEventListener('click', async () => {
                try { await Shared.apiRequest('/api/auth/logout', { method: 'POST' }); } catch (e) {}
                mapAuthUser = null;
                pendingMapAction = null;
                if (Shared.clearAuthSession) Shared.clearAuthSession();
                updateMapLockUI();
                $('#map-unlock-modal').classList.add('hidden');
                showToast('🔒 Map editing locked & signed out.', 'info');
                if (currentScreen === 'map-editor') navigateTo('dashboard');
            });
        }
        if ($('#admin-first-time-form')) {
            $('#admin-first-time-form').addEventListener('submit', async e => {
                e.preventDefault();
                const errEl = $('#map-unlock-error');
                const okEl = $('#map-unlock-success');
                if (errEl) errEl.classList.add('hidden');
                if (okEl) okEl.classList.add('hidden');
                const newPassword = $('#ft-new-password').value || '';
                const confirmPassword = $('#ft-confirm-password').value || '';
                if (newPassword !== confirmPassword) {
                    if (errEl) {
                        errEl.textContent = 'New password and confirm password do not match.';
                        errEl.classList.remove('hidden');
                    }
                    return;
                }
                try {
                    const res = await Shared.apiRequest('/api/auth/admin-first-time-setup', {
                        method: 'POST',
                        body: JSON.stringify({
                            username: ($('#ft-admin-id').value || 'admin').trim(),
                            currentPassword: $('#ft-current-password').value || '',
                            newPassword,
                            confirmPassword,
                        }),
                    });
                    adminNeedsSetup = false;
                    if (res.token && res.user && Shared.setAuthSession) {
                        Shared.setAuthSession(res.token, res.user);
                    }
                    mapAuthUser = res.user;
                    updateMapLockUI();
                    $('#map-unlock-modal').classList.add('hidden');
                    showToast('✅ New Admin password created & unlocked!', 'success');
                    const cb = pendingMapAction;
                    pendingMapAction = null;
                    if (typeof cb === 'function') cb();
                } catch (err) {
                    if (errEl) {
                        errEl.textContent = err.message || 'Could not set new Admin password.';
                        errEl.classList.remove('hidden');
                    }
                }
            });
        }
        if ($('#admin-change-pw-form')) {
            $('#admin-change-pw-form').addEventListener('submit', async e => {
                e.preventDefault();
                const errEl = $('#map-unlock-error');
                const okEl = $('#map-unlock-success');
                if (errEl) errEl.classList.add('hidden');
                if (okEl) okEl.classList.add('hidden');
                const newPassword = $('#cp-new-password').value || '';
                const confirmPassword = $('#cp-confirm-password').value || '';
                if (newPassword !== confirmPassword) {
                    if (errEl) {
                        errEl.textContent = 'New password and confirm password do not match.';
                        errEl.classList.remove('hidden');
                    }
                    return;
                }
                try {
                    const res = await Shared.apiRequest('/api/auth/change-password', {
                        method: 'POST',
                        body: JSON.stringify({
                            currentPassword: $('#cp-current-password').value || '',
                            newPassword,
                            confirmPassword,
                        }),
                    });
                    adminNeedsSetup = false;
                    if (res.token && res.user && Shared.setAuthSession) {
                        Shared.setAuthSession(res.token, res.user);
                    }
                    mapAuthUser = res.user;
                    ['#cp-current-password', '#cp-new-password', '#cp-confirm-password'].forEach(sel => {
                        if ($(sel)) $(sel).value = '';
                    });
                    updateMapLockUI();
                    showToast('✅ Admin password updated successfully!', 'success');
                    const cb = pendingMapAction;
                    pendingMapAction = null;
                    if (typeof cb === 'function') {
                        $('#map-unlock-modal').classList.add('hidden');
                        cb();
                    } else if (okEl) {
                        okEl.textContent = '✅ Admin password updated! Your new password is active now.';
                        okEl.classList.remove('hidden');
                    }
                } catch (err) {
                    if (errEl) {
                        errEl.textContent = err.message || 'Could not update Admin password.';
                        errEl.classList.remove('hidden');
                    }
                }
            });
        }
        const sideChangePwBtn = $('#btn-sidebar-change-pw');
        if (sideChangePwBtn) sideChangePwBtn.addEventListener('click', () => openMapUnlockModal(null, '', { focusChangePw: true }));
        const edChangePwBtn = $('#btn-ed-change-pw');
        if (edChangePwBtn) edChangePwBtn.addEventListener('click', () => openMapUnlockModal(null, '', { focusChangePw: true }));
        if ($('#map-unlock-login-form')) {
            $('#map-unlock-login-form').addEventListener('submit', async e => {
                e.preventDefault();
                const errEl = $('#map-unlock-error');
                if (errEl) errEl.classList.add('hidden');
                try {
                    const res = await Shared.apiRequest('/api/auth/login', {
                        method: 'POST',
                        body: JSON.stringify({
                            username: ($('#unlock-username').value || '').trim(),
                            password: $('#unlock-password').value || '',
                        }),
                    });
                    await finishUnlock(res);
                } catch (err) {
                    if (errEl) {
                        errEl.textContent = err.message || 'Invalid ID or password.';
                        errEl.classList.remove('hidden');
                    }
                }
            });
        }
        if ($('#map-unlock-key-form')) {
            $('#map-unlock-key-form').addEventListener('submit', async e => {
                e.preventDefault();
                const errEl = $('#map-unlock-error');
                if (errEl) errEl.classList.add('hidden');
                try {
                    const res = await Shared.apiRequest('/api/maps/verify-key', {
                        method: 'POST',
                        body: JSON.stringify({
                            securityKey: $('#unlock-security-key').value || '',
                        }),
                    });
                    await finishUnlock(res);
                } catch (err) {
                    if (errEl) {
                        errEl.textContent = err.message || 'Invalid Security Key.';
                        errEl.classList.remove('hidden');
                    }
                }
            });
        }

        const lockBtn = $('#btn-map-auth-status');
        if (lockBtn) {
            lockBtn.addEventListener('click', async () => {
                if (mapAuthUser) {
                    try { await Shared.apiRequest('/api/auth/logout', { method: 'POST' }); } catch (e) {}
                    mapAuthUser = null;
                    if (Shared.clearAuthSession) Shared.clearAuthSession();
                    updateMapLockUI();
                    showToast('🔒 Map editing locked & signed out.', 'info');
                    if (currentScreen === 'map-editor') navigateTo('dashboard');
                } else {
                    openMapUnlockModal(null);
                }
            });
        }

        // Quick Sidebar & Editor Icons: Edit Map / Add Map (Both Protected!)
        const quickMapBtn = $('#btn-quick-map-editor');
        if (quickMapBtn) quickMapBtn.addEventListener('click', () => ensureMapAuth(() => navigateTo('map-editor')));

        const quickAddMapBtn = $('#btn-quick-add-map');
        if (quickAddMapBtn) quickAddMapBtn.addEventListener('click', () => ensureMapAuth(() => openAddMapModal()));

        const edOpenAddBtn = $('#btn-ed-open-add-map');
        if (edOpenAddBtn) edOpenAddBtn.addEventListener('click', () => ensureMapAuth(() => openAddMapModal()));

        // Add New Map Modal Submit
        if ($('#new-map-name')) {
            $('#new-map-name').addEventListener('input', () => {
                const slug = ($('#new-map-name').value || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
                if ($('#new-map-id')) $('#new-map-id').value = slug;
            });
        }
        if ($('#add-map-cancel')) {
            $('#add-map-cancel').addEventListener('click', () => $('#add-map-modal').classList.add('hidden'));
        }
        if ($('#add-map-form')) {
            $('#add-map-form').addEventListener('submit', async e => {
                e.preventDefault();
                const errEl = $('#add-map-error');
                if (errEl) errEl.classList.add('hidden');
                const payload = {
                    name: ($('#new-map-name').value || '').trim(),
                    id: ($('#new-map-id').value || '').trim(),
                    description: ($('#new-map-desc').value || '').trim(),
                    template: $('#new-map-template').value || 'blank',
                    activate: Boolean($('#new-map-activate').checked),
                };
                try {
                    const res = await Shared.apiRequest('/api/maps', { method: 'POST', body: JSON.stringify(payload) });
                    if (res.campus) applyCampusPayload({ backendOnline: true, ...res.campus });
                    populateDropdowns();
                    $('#add-map-modal').classList.add('hidden');
                    showToast(`🗺️ Created map '${res.name}'!`, 'success');
                    navigateTo('map-editor');
                    renderMapEditor();
                } catch (err) {
                    if (err.status === 401) {
                        $('#add-map-modal').classList.add('hidden');
                        handleApiError(err, 'Authorization required', () => openAddMapModal());
                        return;
                    }
                    if (errEl) {
                        errEl.textContent = err.message || 'Could not create map.';
                        errEl.classList.remove('hidden');
                    }
                }
            });
        }

        // Switch Active Map / Delete Map
        if ($('#btn-ed-switch-map')) {
            $('#btn-ed-switch-map').addEventListener('click', () => ensureMapAuth(async () => {
                const targetId = $('#ed-map-select') ? $('#ed-map-select').value : '';
                if (!targetId) return;
                try {
                    const res = await Shared.apiRequest(`/api/maps/${encodeURIComponent(targetId)}/activate`, { method: 'POST', body: '{}' });
                    if (res.campus) applyCampusPayload({ backendOnline: true, ...res.campus });
                    currentRoute = null;
                    populateDropdowns();
                    renderMapEditor();
                    refreshAll();
                    showToast(`🔄 Switched active map to '${res.name}'`, 'success');
                } catch (err) {
                    handleApiError(err);
                }
            }));
        }
        if ($('#btn-ed-delete-map')) {
            $('#btn-ed-delete-map').addEventListener('click', () => ensureMapAuth(async () => {
                const targetId = $('#ed-map-select') ? $('#ed-map-select').value : '';
                if (!targetId) return;
                try {
                    const res = await Shared.apiRequest(`/api/maps/${encodeURIComponent(targetId)}`, { method: 'DELETE' });
                    if (res.campus) applyCampusPayload({ backendOnline: true, ...res.campus });
                    currentRoute = null;
                    populateDropdowns();
                    renderMapEditor();
                    refreshAll();
                    showToast(`🗑️ Deleted map '${targetId}'`, 'info');
                } catch (err) {
                    handleApiError(err);
                }
            }));
        }

        const edRefreshBtn = $('#btn-ed-refresh');
        if (edRefreshBtn) {
            edRefreshBtn.addEventListener('click', async () => {
                await syncCampusFromSource();
                renderMapEditor();
                showToast('🗺️ Map refreshed', 'info');
            });
        }

        $$('#ed-floor-tabs .floor-tab').forEach(tab => {
            tab.addEventListener('click', () => {
                $$('#ed-floor-tabs .floor-tab').forEach(t => t.classList.remove('active'));
                tab.classList.add('active');
                edActiveFloor = tab.dataset.edFloor;
                if (edActiveFloor === '0' || edActiveFloor === '1') {
                    $('#ed-node-floor').value = edActiveFloor;
                }
                renderMapEditor();
            });
        });

        $$('.ed-preset-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                const type = btn.dataset.type === 'custom' ? 'room' : btn.dataset.type;
                const emoji = btn.dataset.emoji || '📍';
                const prefix = (btn.dataset.prefix || 'custom').toLowerCase();
                const slug = `${prefix}-${Math.floor(100 + Math.random() * 899)}`;
                $('#ed-node-id').value = slug;
                $('#ed-node-name').value = `${btn.dataset.prefix} ${Math.floor(1 + Math.random() * 99)}`;
                $('#ed-node-type').value = type;
                $('#ed-node-emoji').value = emoji;
                showToast(`Preset loaded: ${btn.textContent.trim()} — click map to place or Save`, 'info');
            });
        });

        const edSvg = $('#editor-campus-map');
        if (edSvg) {
            edSvg.addEventListener('pointerdown', ev => {
                const target = ev.target.closest('[data-node-id]');
                if (target) {
                    const nid = target.getAttribute('data-node-id');
                    const n = NODES[nid];
                    if (n) {
                        edDraggingId = nid;
                        $('#ed-node-id').value = nid;
                        $('#ed-node-name').value = n.name;
                        $('#ed-node-type').value = n.type || 'room';
                        $('#ed-node-floor').value = String(n.floor ?? 0);
                        $('#ed-node-emoji').value = n.emoji || '📍';
                        $('#ed-node-x').value = Math.round(n.x);
                        $('#ed-node-y').value = Math.round(n.y);
                        ev.preventDefault();
                        return;
                    }
                }
                const c = svgCoordsFromEvent(edSvg, ev);
                $('#ed-node-x').value = c.x;
                $('#ed-node-y').value = c.y;
                $('#ed-cursor-coords').textContent = `Selected X:${c.x}, Y:${c.y}`;
            });

            edSvg.addEventListener('pointermove', ev => {
                if (!edDraggingId || !NODES[edDraggingId]) return;
                const c = svgCoordsFromEvent(edSvg, ev);
                NODES[edDraggingId].x = c.x;
                NODES[edDraggingId].y = c.y;
                $('#ed-node-x').value = c.x;
                $('#ed-node-y').value = c.y;
                $('#ed-cursor-coords').textContent = `Moving ${edDraggingId} → (${c.x}, ${c.y})`;
                renderMapEditor();
            });

            window.addEventListener('pointerup', async () => {
                if (!edDraggingId) return;
                const nid = edDraggingId;
                edDraggingId = null;
                const n = NODES[nid];
                if (!n) return;
                try {
                    const res = await Shared.apiRequest('/api/nodes', {
                        method: 'POST',
                        body: JSON.stringify({
                            id: nid, name: n.name, floor: n.floor, type: n.type,
                            emoji: n.emoji || '📍', x: n.x, y: n.y,
                        }),
                    });
                    if (res.campus) applyCampusPayload({ backendOnline: true, ...res.campus });
                    renderMapEditor();
                    showToast(`📍 Moved ${n.name} to (${Math.round(n.x)}, ${Math.round(n.y)})`, 'success');
                } catch (err) {
                    handleApiError(err);
                }
            });
        }

        const saveNodeBtn = $('#btn-ed-save-node');
        if (saveNodeBtn) {
            saveNodeBtn.addEventListener('click', async () => {
                const payload = {
                    id: ($('#ed-node-id').value || '').trim().toLowerCase().replace(/\s+/g, '-'),
                    name: ($('#ed-node-name').value || '').trim(),
                    type: $('#ed-node-type').value,
                    floor: parseInt($('#ed-node-floor').value, 10) || 0,
                    emoji: ($('#ed-node-emoji').value || '📍').trim(),
                    x: parseFloat($('#ed-node-x').value) || 200,
                    y: parseFloat($('#ed-node-y').value) || 200,
                };
                if (!payload.id || !payload.name) {
                    showToast('Please enter both Landmark ID and Name', 'warning');
                    return;
                }
                try {
                    const res = await Shared.apiRequest('/api/nodes', { method: 'POST', body: JSON.stringify(payload) });
                    if (res.campus) applyCampusPayload({ backendOnline: true, ...res.campus });
                    populateDropdowns();
                    renderMapEditor();
                    showToast(`✅ Landmark '${payload.name}' ${res.action}!`, 'success');
                } catch (err) {
                    handleApiError(err);
                }
            });
        }

        const delNodeBtn = $('#btn-ed-del-node');
        if (delNodeBtn) {
            delNodeBtn.addEventListener('click', async () => {
                const nid = ($('#ed-node-id').value || '').trim();
                if (!nid) {
                    showToast('Select or enter a Landmark ID to delete', 'warning');
                    return;
                }
                try {
                    const res = await Shared.apiRequest(`/api/nodes/${encodeURIComponent(nid)}`, { method: 'DELETE' });
                    if (res.campus) applyCampusPayload({ backendOnline: true, ...res.campus });
                    populateDropdowns();
                    renderMapEditor();
                    showToast(`🗑️ Deleted landmark '${nid}'`, 'info');
                } catch (err) {
                    handleApiError(err);
                }
            });
        }

        const autoDistBtn = $('#btn-ed-auto-dist');
        if (autoDistBtn) {
            autoDistBtn.addEventListener('click', () => {
                const f = NODES[$('#ed-edge-from').value];
                const t = NODES[$('#ed-edge-to').value];
                if (!f || !t) return;
                const px = Math.hypot(f.x - t.x, f.y - t.y);
                const estMeters = Math.max(2, Math.round(px / 7.5));
                $('#ed-edge-dist').value = estMeters;
                showToast(`📏 Estimated distance: ${estMeters} m`, 'info');
            });
        }

        const saveEdgeBtn = $('#btn-ed-save-edge');
        if (saveEdgeBtn) {
            saveEdgeBtn.addEventListener('click', async () => {
                const type = $('#ed-edge-type').value;
                const payload = {
                    id: ($('#ed-edge-id').value || '').trim() || `e${EDGES.length + 1}`,
                    from: $('#ed-edge-from').value,
                    to: $('#ed-edge-to').value,
                    type,
                    distance: parseFloat($('#ed-edge-dist').value) || 10,
                    slope: parseFloat($('#ed-edge-slope').value) || 0,
                    width: parseFloat($('#ed-edge-width').value) || 150,
                    stepFree: type === 'stairs' ? false : $('#ed-edge-stepfree').checked,
                    label: ($('#ed-edge-label').value || '').trim(),
                };
                try {
                    const res = await Shared.apiRequest('/api/edges', { method: 'POST', body: JSON.stringify(payload) });
                    if (res.campus) applyCampusPayload({ backendOnline: true, ...res.campus });
                    renderMapEditor();
                    showToast(`✅ Path '${payload.id}' (${payload.distance} m) ${res.action}!`, 'success');
                } catch (err) {
                    handleApiError(err);
                }
            });
        }

        const delEdgeBtn = $('#btn-ed-del-edge');
        if (delEdgeBtn) {
            delEdgeBtn.addEventListener('click', async () => {
                const eid = ($('#ed-edge-id').value || '').trim();
                if (!eid) return;
                try {
                    const res = await Shared.apiRequest(`/api/edges/${encodeURIComponent(eid)}`, { method: 'DELETE' });
                    if (res.campus) applyCampusPayload({ backendOnline: true, ...res.campus });
                    renderMapEditor();
                    showToast(`🗑️ Deleted path '${eid}'`, 'info');
                } catch (err) {
                    handleApiError(err);
                }
            });
        }

        // Live poll for VisionRoute observations & barrier updates
        setInterval(async () => {
            if (document.hidden) return;
            await syncCampusFromSource();
            refreshAll();
        }, 8000);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
