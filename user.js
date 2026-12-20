// ============================================================
// AccessRoute — Wheelchair User Campus Navigator (Phase-2)
// Supports 5-Building A* Routing, 1:12 Slope Limit, Spoken Turn-by-Turn
// Directions (EN/TE/HI), Photo Barrier Reporting + 24h Expiry, RBAC & Onboarding
// ============================================================

(function () {
    'use strict';

    const Shared = window.AccessRouteShared;
    const I18n = window.AccessRouteI18n;
    const { NODE_EMOJIS, NODE_ICONS } = Shared;

    const PROFILES = {
        manual: { stepFree: true, maxSlope: 8,   minWidth: 75 },
        std112: { stepFree: true, maxSlope: 8.3, minWidth: 75 },
        power:  { stepFree: true, maxSlope: 10,  minWidth: 80 },
        custom: { stepFree: true, maxSlope: 10,  minWidth: 70 },
    };

    let backendOnline = false;
    let NODES = JSON.parse(JSON.stringify(Shared.FALLBACK_NODES));
    let EDGES = JSON.parse(JSON.stringify(Shared.FALLBACK_EDGES));
    let FACILITIES = JSON.parse(JSON.stringify(Shared.FALLBACK_FACILITIES));
    const activeBarriers = new Map();
    let dualMaps = null;
    let currentRoute = null;
    let activeFloor = 'both';
    let currentProfile = 'manual';
    let lastBarrierSignature = '';
    let voiceEnabled = true;
    let pendingReportPhotoDataUrl = '';
    let obStepIdx = 0;

    const $ = s => document.querySelector(s);
    const $$ = s => document.querySelectorAll(s);

    function computeSignature() {
        return Array.from(activeBarriers.entries())
            .sort((a, b) => a[0].localeCompare(b[0]))
            .map(([k, v]) => `${k}:${v.reason}:${v.confirmedCount || 1}`)
            .join('|');
    }

    function speakIfEnabled(text, opts = {}) {
        if (!voiceEnabled || !text) return;
        I18n.speakText(text, I18n.getLang(), opts);
    }

    async function syncCampusState(announceChanges = false) {
        const prevSig = lastBarrierSignature;
        const prevCount = activeBarriers.size;

        const data = await Shared.loadCampusData();
        backendOnline = Boolean(data.backendOnline);
        dualMaps = data.dualMaps || Shared.createDualCampusMaps(data);
        NODES = dualMaps.wheelchairMap.nodes;
        EDGES = dualMaps.wheelchairMap.edges;
        FACILITIES = data.facilities || [];

        activeBarriers.clear();
        const wcList = data.wheelchairBarriers ||
            (data.activeBarriers || []).filter(item => item.scope ? item.scope === 'wheelchair' : item.affectsWheelchair !== false);
        wcList.forEach(item => {
            activeBarriers.set(item.edgeId, {
                barrierId: item.barrierId,
                scope: 'wheelchair',
                reason: item.reason || 'out-of-service',
                reportedAt: item.reportedAt ? new Date(item.reportedAt) : new Date(),
                expiresAt: item.expiresAt || null,
                confirmedCount: item.confirmedCount || 1,
                reportedBy: item.reportedBy || 'Campus Admin',
                verificationStatus: item.verificationStatus || 'Verified',
                notes: item.notes || '',
                imageReference: item.imageReference || null,
                affectsWheelchair: true,
                affectsBlind: false,
            });
        });

        const newSig = computeSignature();
        const newCount = activeBarriers.size;
        lastBarrierSignature = newSig;

        if (announceChanges && newSig !== prevSig) {
            updateCampusStatusUI();
            refreshMap();
            if ($('#source').value && $('#destination').value) {
                findRoute({ speakResult: false, logUsage: false });
            }
            if (newCount > prevCount) {
                const msg = I18n.t('speakAlertUpdated')(newCount);
                showToast(msg, 'warning', 4500);
                speakIfEnabled(msg);
            } else if (newCount < prevCount) {
                const msg = I18n.t('speakAlertCleared');
                showToast(msg, 'success', 4000);
                speakIfEnabled(msg);
            }
        }
    }

    function populateDropdowns() {
        const src = $('#source'), dst = $('#destination');
        const repSeg = $('#wc-report-segment');
        const prevSrc = src.value, prevDst = dst.value, prevRep = repSeg ? repSeg.value : '';
        const lang = I18n.getLang();
        const floors = { 0: [], 1: [] };
        for (const [, node] of Object.entries(NODES)) {
            if (node.type !== 'junction') floors[node.floor].push(node);
        }
        const floorTitles = {
            0: lang === 'te' ? '— గ్రౌండ్ ఫ్లోర్ —' : (lang === 'hi' ? '— भूतल (GF) —' : '— Ground Floor —'),
            1: lang === 'te' ? '— మొదటి అంతస్తు (1F) —' : (lang === 'hi' ? '— पहली मंज़िल (1F) —' : '— First Floor —'),
        };
        for (const select of [src, dst]) {
            select.innerHTML = '';
            for (const [floor, nodes] of Object.entries(floors)) {
                const group = document.createElement('optgroup');
                group.label = floorTitles[floor];
                for (const node of nodes) {
                    const opt = document.createElement('option');
                    opt.value = node.id;
                    const localizedName = I18n.nodeName(node.id, node.name, lang);
                    opt.textContent = `${node.emoji || NODE_EMOJIS[node.id] || NODE_ICONS[node.type] || ''} ${localizedName}`;
                    group.appendChild(opt);
                }
                select.appendChild(group);
            }
        }
        src.value = prevSrc && NODES[prevSrc] ? prevSrc : 'main-gate';
        dst.value = prevDst && NODES[prevDst] ? prevDst : 'seminar-hall';

        if (repSeg) {
            repSeg.innerHTML = '';
            EDGES.filter(e => e.stepFree).forEach(edge => {
                const fromN = I18n.nodeName(edge.from, NODES[edge.from]?.name || edge.from, lang);
                const toN = I18n.nodeName(edge.to, NODES[edge.to]?.name || edge.to, lang);
                const opt = document.createElement('option');
                opt.value = edge.id;
                opt.textContent = `${edge.id}: ${fromN} ↔ ${toN} (${I18n.edgeLabel(edge.id, edge.label, lang)})`;
                repSeg.appendChild(opt);
            });
            repSeg.value = prevRep || 'e12';
        }
        const repReason = $('#wc-report-reason');
        if (repReason) {
            Array.from(repReason.options).forEach(opt => {
                opt.textContent = I18n.reasonLabel(opt.value, opt.textContent, lang);
            });
        }
    }

    function getConstraints() {
        return {
            mode: 'wheelchair',
            stepFree: $('#chk-step-free').checked,
            maxSlope: parseFloat($('#slider-slope').value),
            minWidth: parseInt($('#slider-width').value, 10),
        };
    }

    function logRouteAnalyticsToServer(source, destination, constraints) {
        if (!backendOnline) return;
        const params = new URLSearchParams({
            source,
            destination,
            mode: 'wheelchair',
            stepFree: String(constraints.stepFree),
            maxSlope: String(constraints.maxSlope),
            minWidth: String(constraints.minWidth),
            profile: currentProfile,
            recordUsage: '1',
        });
        Shared.apiRequest(`/api/route?${params.toString()}`).catch(() => {});
    }

    function findRoute(opts = {}) {
        const source = $('#source').value, destination = $('#destination').value;
        if (source === destination) {
            $('#route-details').innerHTML = `<p class="empty-state">${I18n.t('samePlaceMsg')}</p>`;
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
            const steps = showRouteFound(route, constraints, elapsed);
            $('#safety-alert-overlay').classList.add('hidden');
            if (opts.logUsage !== false) logRouteAnalyticsToServer(source, destination, constraints);
            if (opts.speakResult) speakAllRouteSteps(source, destination, route, steps);
        } else {
            showRouteNotFound(source, destination, constraints);
            showSafetyAlert();
            if (opts.speakResult) {
                const dstLabel = I18n.nodeName(destination, NODES[destination]?.name || destination);
                speakIfEnabled(I18n.t('speakNoRoute')(dstLabel));
            }
        }
    }

    function speakAllRouteSteps(source, destination, route, steps) {
        if (!voiceEnabled || !route || !steps) return;
        const lang = I18n.getLang();
        const srcLabel = I18n.nodeName(source, NODES[source]?.name || source, lang);
        const dstLabel = I18n.nodeName(destination, NODES[destination]?.name || destination, lang);
        const intro = I18n.t('speakRouteIntro')(srcLabel, dstLabel, route.totalDistance, steps.length);
        I18n.speakText(intro, lang, { queue: false });
        steps.forEach((st, idx) => {
            const line = I18n.t('speakStepLine')(idx + 1, steps.length, st.fromClean, st.toClean, st.detail, st.distance);
            I18n.speakText(line, lang, { queue: true });
        });
    }

    function showRouteFound(route, constraints, time) {
        const lang = I18n.getLang();
        const steps = [];
        const warnings = [];
        for (let i = 0; i < route.edges.length; i++) {
            const edge = route.edges[i];
            const toId = route.path[i + 1];
            const fromId = route.path[i];
            const toNode = NODES[toId];
            const fromNode = NODES[fromId];
            let icon = '➡️';
            if (edge.type === 'lift') icon = '🛗';
            else if (edge.type === 'ramp') icon = '♿';
            else if (edge.type === 'kerb') icon = '↘️';
            else if (edge.type === 'stairs') icon = '🪜';
            else if (edge.type === 'door') icon = '🚪';

            const fromName = I18n.nodeName(fromId, fromNode.name, lang);
            const toName = I18n.nodeName(toId, toNode.name, lang);
            if (edge.slope > 5 && edge.slope <= constraints.maxSlope) warnings.push(`${I18n.edgeLabel(edge.id, edge.label, lang)} (${edge.slope}%)`);
            if (edge.width < 85 && edge.width >= constraints.minWidth) warnings.push(`${toName}: ${edge.width} cm`);

            const fromEmoji = fromNode.emoji || NODE_EMOJIS[fromId] || '';
            const toEmoji = toNode.emoji || NODE_EMOJIS[toId] || '';
            steps.push({
                icon,
                from: `${fromEmoji} ${fromName}`.trim(),
                to: `${toEmoji} ${toName}`.trim(),
                fromClean: fromName,
                toClean: toName,
                detail: I18n.edgeLabel(edge.id, edge.label, lang),
                distance: edge.distance,
                hasLift: edge.type === 'lift',
            });
        }
        const estTime = Math.ceil(route.totalDistance / 58);
        let warningHTML = '';
        if (warnings.length) {
            warningHTML = `<div class="route-summary route-warning"><h4>${I18n.t('noticesHeader')}</h4>${warnings.map(w => `<p style="font-size:0.78rem;color:#9A3412">• ${w}</p>`).join('')}</div>`;
        }

        const summaryText = I18n.t('routeSummaryLine')(route.totalDistance, estTime, route.path.length - 1, time);
        $('#route-details').innerHTML = `
            <div class="route-summary route-found">
                <h4>${I18n.t('verifiedRouteTitle')}</h4>
                <p><strong>${route.totalDistance} m</strong> · ${summaryText}</p>
            </div>
            ${warningHTML}
            <ol class="route-steps">${steps.map((s, i) => `
                <li class="route-step">
                    <span class="step-icon ${i === 0 ? 'step-start' : i === steps.length - 1 ? 'step-end' : ''}">${i === 0 ? 'A' : i === steps.length - 1 ? 'B' : i + 1}</span>
                    <div>
                        <div class="step-text">${s.icon} ${s.from} → ${s.to}</div>
                        <div class="step-meta">${s.detail} · ${s.distance} m</div>
                        <button type="button" class="step-speak-btn" data-step-idx="${i}">🔊 ${i + 1}</button>
                    </div>
                </li>`).join('')}</ol>`;

        $('#route-details').querySelectorAll('.step-speak-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                const idx = parseInt(btn.dataset.stepIdx, 10);
                const st = steps[idx];
                if (st) {
                    I18n.speakText(I18n.t('speakStepLine')(idx + 1, steps.length, st.fromClean, st.toClean, st.detail, st.distance), lang, { queue: false });
                }
            });
        });
        return steps;
    }

    function showRouteNotFound(source, destination) {
        const lang = I18n.getLang();
        const sName = I18n.nodeName(source, NODES[source]?.name || source, lang);
        const dName = I18n.nodeName(destination, NODES[destination]?.name || destination, lang);
        $('#route-details').innerHTML = `
            <div class="route-summary route-not-found">
                <h4>${I18n.t('noSafeRouteTitle')}</h4>
                <p><strong>${sName}</strong> → <strong>${dName}</strong></p>
                <p>${I18n.t('noSafeRouteBody')}</p>
                <p style="margin-top:6px; font-weight:600; color:#DC2626;">${I18n.t('noSafeRouteSafety')}</p>
            </div>`;
    }

    function showSafetyAlert() {
        const overlay = $('#safety-alert-overlay');
        overlay.classList.remove('hidden');
        const blockedItems = $('#safety-blocked-items');
        blockedItems.innerHTML = '';
        for (const [edgeId, info] of activeBarriers) {
            const facility = FACILITIES.find(f => f.edgeId === edgeId);
            const edge = EDGES.find(e => e.id === edgeId);
            const lang = I18n.getLang();
            const name = facility ? `${facility.icon} ${I18n.facilityName(edgeId, facility.name, lang)}` : (edge ? I18n.edgeLabel(edgeId, edge.label, lang) : edgeId);
            const loc = facility ? I18n.facilityLocation(edgeId, facility.location, lang) : I18n.t('userCampusSegFallback');
            blockedItems.innerHTML += `
                <div class="safety-blocked-item">
                    <strong>${name}</strong> — ${I18n.reasonLabel(info.reason, Shared.REASON_LABELS[info.reason] || info.reason, lang)} (${loc})
                </div>`;
        }
    }

    function applyProfile(name) {
        currentProfile = name;
        const p = PROFILES[name] || PROFILES.manual;
        $$('.profile-btn').forEach(b => b.classList.toggle('active', b.dataset.profile === name));
        $('#chk-step-free').checked = p.stepFree;
        $('#slider-slope').value = p.maxSlope;
        $('#val-slope').textContent = p.maxSlope + '%';
        $('#slider-width').value = p.minWidth;
        $('#val-width').textContent = p.minWidth + ' cm';
    }

    function updateCampusStatusUI() {
        const count = activeBarriers.size;
        const dot = $('#user-status-dot');
        const text = $('#user-status-text');
        const banner = $('#user-barrier-banner');
        const bannerMsg = $('#user-barrier-msg');
        const advisory = $('#user-barriers-summary');
        const confirmList = $('#user-barriers-confirm-list');

        if (count === 0) {
            dot.className = 'status-dot green';
            text.textContent = I18n.t('allFacilitiesNormal');
            banner.classList.add('hidden');
            advisory.innerHTML = I18n.t('allOpsHtml');
            if (confirmList) confirmList.innerHTML = '';
        } else {
            dot.className = count > 1 ? 'status-dot red' : 'status-dot orange';
            text.textContent = I18n.t('barriersActiveCount')(count);
            const blockedNames = [];
            const rowsHtml = [];
            for (const [edgeId, info] of activeBarriers) {
                const fac = FACILITIES.find(f => f.edgeId === edgeId);
                const edge = EDGES.find(e => e.id === edgeId);
                const lang = I18n.getLang();
                const title = fac ? `${fac.icon} ${I18n.facilityName(edgeId, fac.name, lang)}` : `🚧 ${edge ? I18n.edgeLabel(edgeId, edge.label, lang) : edgeId}`;
                blockedNames.push(title);
                const expTxt = info.expiresAt ? new Date(info.expiresAt).toLocaleString(lang === 'te' ? 'te-IN' : (lang === 'hi' ? 'hi-IN' : 'en-IN')) : '24h';
                rowsHtml.push(`
                    <div style="border:1px solid #FED7AA; background:#FFFBEB; border-radius:8px; padding:8px; font-size:0.76rem;">
                        <div><strong>${title}</strong> · ${I18n.statusLabel(info.verificationStatus || 'Active', lang)}</div>
                        <div style="color:#78350F; margin:2px 0;">⏳ ${expTxt} (x${info.confirmedCount || 1})</div>
                        ${info.barrierId ? `<button type="button" class="btn btn-outline btn-confirm-barrier" data-barrier-id="${info.barrierId}" style="margin-top:4px; padding:4px 8px; font-size:0.72rem;">${I18n.t('repConfirmActiveBtn')}</button>` : ''}
                    </div>
                `);
            }
            bannerMsg.textContent = I18n.t('liveAdvisoryBanner')(blockedNames.join(', '));
            banner.className = count > 1 ? 'user-live-alert danger' : 'user-live-alert';
            banner.classList.remove('hidden');
            advisory.innerHTML = `⚠️ <strong>${blockedNames.join(' · ')}</strong>`;
            if (confirmList) {
                confirmList.innerHTML = rowsHtml.join('');
                confirmList.querySelectorAll('.btn-confirm-barrier').forEach(btn => {
                    btn.addEventListener('click', () => handleConfirmBarrier(btn.dataset.barrierId));
                });
            }
        }
    }

    async function handleConfirmBarrier(barrierId) {
        try {
            if (backendOnline) {
                await Shared.apiRequest(`/api/barriers/${encodeURIComponent(barrierId)}/confirm`, { method: 'POST' });
                await syncCampusState(false);
                updateCampusStatusUI();
                showToast(I18n.t('userBarrierConfirmed24h'), 'success');
            }
        } catch (err) {
            showToast(err.message, 'danger');
        }
    }

    function refreshMap() {
        Shared.renderCampusSVG($('#campus-map'), {
            nodesMap: NODES,
            edgesList: EDGES,
            activeBarriersMap: activeBarriers,
            currentRoute,
            sourceId: $('#source') ? $('#source').value : null,
            destId: $('#destination') ? $('#destination').value : null,
            activeFloor,
            verifiedHazards: [],
        });
    }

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
        }, duration || 3800);
    }

    // ============================================================
    // R2: BARRIER REPORT MODAL (WITH PHOTO & SAMPLE GENERATOR)
    // ============================================================

    function createSampleLiftPhotoDataUrl() {
        const canvas = document.createElement('canvas');
        canvas.width = 480;
        canvas.height = 320;
        const ctx = canvas.getContext('2d');
        ctx.fillStyle = '#E2E8F0';
        ctx.fillRect(0, 0, 480, 320);
        ctx.fillStyle = '#475569';
        ctx.fillRect(140, 35, 200, 260);
        ctx.fillStyle = '#FACC15';
        ctx.fillRect(160, 120, 160, 70);
        ctx.fillStyle = '#991B1B';
        ctx.font = 'bold 20px sans-serif';
        ctx.fillText('OUT OF SERVICE', 166, 155);
        ctx.fillStyle = '#0F172A';
        ctx.font = '13px sans-serif';
        ctx.fillText('Lift Door Fault Reported', 170, 178);
        return canvas.toDataURL('image/jpeg', 0.85);
    }

    function openReportModal() {
        $('#wc-report-error').textContent = '';
        $('#wc-report-modal').classList.remove('hidden');
    }

    async function submitWheelchairBarrierReport() {
        const edgeId = $('#wc-report-segment').value;
        const reason = $('#wc-report-reason').value;
        const location = $('#wc-report-location').value.trim() || `Segment ${edgeId}`;
        const notes = $('#wc-report-notes').value.trim();
        const errEl = $('#wc-report-error');
        errEl.textContent = '';

        if (!pendingReportPhotoDataUrl) {
            errEl.textContent = I18n.t('userPhotoRequired');
            return;
        }

        const t0 = performance.now();
        try {
            if (backendOnline) {
                await Shared.apiRequest('/api/barriers/report', {
                    method: 'POST',
                    body: JSON.stringify({
                        edgeId,
                        reason,
                        location,
                        notes,
                        imageDataUrl: pendingReportPhotoDataUrl,
                    }),
                });
                await syncCampusState(false);
            } else {
                activeBarriers.set(edgeId, {
                    scope: 'wheelchair',
                    reason,
                    reportedAt: new Date(),
                    expiresAt: new Date(Date.now() + 24 * 3600 * 1000).toISOString(),
                    confirmedCount: 1,
                    reportedBy: 'Wheelchair User',
                    notes,
                    verificationStatus: 'Pending Verification',
                    affectsWheelchair: true,
                    affectsBlind: false,
                });
                Shared.writeLocalBarriers(activeBarriers, 'wheelchair');
            }
            updateCampusStatusUI();
            findRoute({ speakResult: false, logUsage: false });
            const ms = (performance.now() - t0).toFixed(1);
            $('#wc-report-modal').classList.add('hidden');
            $('#wc-report-notes').value = '';
            pendingReportPhotoDataUrl = '';
            $('#wc-report-photo-preview').style.display = 'none';
            const spoken = I18n.t('speakBarrierReported')(location);
            showToast(I18n.t('userBarrierReroutedToast')(ms), 'warning', 4500);
            speakIfEnabled(spoken);
        } catch (err) {
            errEl.textContent = err.message || I18n.t('userCouldNotSubmit');
        }
    }

    // ============================================================
    // R5: FIRST-RUN 5-STEP REPLAYABLE ONBOARDING
    // ============================================================

    function renderOnboardingSlide() {
        const steps = I18n.t('obSteps') || I18n.DICT.en.obSteps;
        if (obStepIdx < 0) obStepIdx = 0;
        if (obStepIdx >= steps.length) obStepIdx = steps.length - 1;
        const step = steps[obStepIdx];
        $('#ob-step-counter').textContent = `${obStepIdx + 1} / ${steps.length}`;
        $('#ob-step-title').textContent = step.title;
        $('#ob-step-body').textContent = step.body;
        $('#btn-ob-prev').style.visibility = obStepIdx === 0 ? 'hidden' : 'visible';
        $('#btn-ob-next').textContent = obStepIdx === steps.length - 1 ? I18n.t('obDone') : I18n.t('obNext');
        $('#ob-dots').innerHTML = steps.map((_, idx) => `<span class="ob-dot ${idx === obStepIdx ? 'active' : ''}"></span>`).join('');
    }

    function openOnboarding(step = 0) {
        obStepIdx = step;
        renderOnboardingSlide();
        $('#onboarding-overlay').classList.remove('hidden');
    }

    function closeOnboarding() {
        $('#onboarding-overlay').classList.add('hidden');
        try { localStorage.setItem('accessroute_onboarding_done', '1'); } catch (e) {}
    }

    // ============================================================
    // LANGUAGE SWITCHING & INITIALIZATION
    // ============================================================

    function applyLanguage(lang, opts = {}) {
        const active = I18n.setLang(lang);
        $$('.lang-pill-btn').forEach(btn => btn.classList.toggle('active', btn.dataset.lang === active));
        I18n.applyDomTranslations(document, active);
        const ageSel = $('#user-age-group');
        if (ageSel && I18n.getAgeGroup) ageSel.value = I18n.getAgeGroup();
        const voiceBtn = $('#btn-voice-toggle');
        if (voiceBtn) voiceBtn.textContent = voiceEnabled ? I18n.t('btnVoiceMute') : I18n.t('btnVoiceMuted');
        populateDropdowns();
        updateCampusStatusUI();
        if (!$('#onboarding-overlay').classList.contains('hidden')) renderOnboardingSlide();
        if (opts.recompute !== false) findRoute({ speakResult: Boolean(opts.speak), logUsage: false });
    }

    async function init() {
        await Shared.checkBackend();

        await syncCampusState(false);
        applyProfile('manual');
        applyLanguage(I18n.getLang(), { recompute: true, speak: false });

        // First-run onboarding check (max 5 steps, replayable anytime)
        const skipParam = new URLSearchParams(window.location.search).get('skipOnboarding') === '1';
        let obDone = false;
        try { obDone = localStorage.getItem('accessroute_onboarding_done') === '1'; } catch (e) {}
        if (!skipParam && !obDone) openOnboarding(0);

        // Bind language switcher
        $$('.lang-pill-btn').forEach(btn => {
            btn.addEventListener('click', () => applyLanguage(btn.dataset.lang, { recompute: true, speak: true }));
        });

        // Voice Age Group selector (Children / Elder / Old People)
        const ageSel = $('#user-age-group');
        if (ageSel && I18n.setAgeGroup) {
            ageSel.value = I18n.getAgeGroup();
            ageSel.addEventListener('change', () => {
                const chosen = I18n.setAgeGroup(ageSel.value);
                const key = chosen === 'children' ? 'agePreviewChildren' : (chosen === 'old' ? 'agePreviewOld' : 'agePreviewElder');
                voiceEnabled = true;
                $('#btn-voice-toggle').setAttribute('aria-pressed', 'true');
                $('#btn-voice-toggle').textContent = I18n.t('btnVoiceMute');
                I18n.speakText(I18n.t(key), I18n.getLang(), { ageGroup: chosen, queue: false });
            });
            window.addEventListener('storage', () => {
                ageSel.value = I18n.getAgeGroup();
            });
        }

        // Voice toggle & Speak Full Route
        $('#btn-voice-toggle').addEventListener('click', () => {
            voiceEnabled = !voiceEnabled;
            $('#btn-voice-toggle').setAttribute('aria-pressed', String(voiceEnabled));
            $('#btn-voice-toggle').textContent = voiceEnabled ? I18n.t('btnVoiceMute') : I18n.t('btnVoiceMuted');
            if (!voiceEnabled && 'speechSynthesis' in window) window.speechSynthesis.cancel();
        });
        $('#btn-speak-route').addEventListener('click', () => {
            voiceEnabled = true;
            $('#btn-voice-toggle').setAttribute('aria-pressed', 'true');
            $('#btn-voice-toggle').textContent = I18n.t('btnVoiceMute');
            findRoute({ speakResult: true, logUsage: false });
        });

        // Routing controls
        $('#btn-find-route').addEventListener('click', () => findRoute({ speakResult: false, logUsage: true }));
        $('#btn-swap').addEventListener('click', () => {
            const s = $('#source'), d = $('#destination');
            [s.value, d.value] = [d.value, s.value];
            findRoute({ speakResult: false, logUsage: false });
        });
        $('#source').addEventListener('change', () => findRoute({ speakResult: false, logUsage: false }));
        $('#destination').addEventListener('change', () => findRoute({ speakResult: false, logUsage: false }));

        $$('.quick-chip').forEach(chip => {
            chip.addEventListener('click', () => {
                const destId = chip.dataset.dest;
                if (destId && NODES[destId]) {
                    $('#destination').value = destId;
                    findRoute({ speakResult: false, logUsage: true });
                    showToast(`📍 ${I18n.nodeName(destId, NODES[destId].name)}`, 'info', 2500);
                }
            });
        });

        $$('.profile-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                applyProfile(btn.dataset.profile);
                findRoute({ speakResult: false, logUsage: false });
            });
        });
        $('#slider-slope').addEventListener('input', e => { $('#val-slope').textContent = e.target.value + '%'; });
        $('#slider-slope').addEventListener('change', () => { currentProfile = 'custom'; findRoute({ speakResult: false, logUsage: false }); });
        $('#slider-width').addEventListener('input', e => { $('#val-width').textContent = e.target.value + ' cm'; });
        $('#slider-width').addEventListener('change', () => { currentProfile = 'custom'; findRoute({ speakResult: false, logUsage: false }); });
        $('#chk-step-free').addEventListener('change', () => findRoute({ speakResult: false, logUsage: false }));

        $$('.floor-tab').forEach(tab => {
            tab.addEventListener('click', () => {
                $$('.floor-tab').forEach(t => t.classList.remove('active'));
                tab.classList.add('active');
                activeFloor = tab.dataset.floor;
                refreshMap();
            });
        });

        $('#campus-map').addEventListener('click', e => {
            const target = e.target.closest('[data-node-id]');
            if (!target) return;
            const nodeId = target.getAttribute('data-node-id');
            if (!nodeId || !NODES[nodeId] || NODES[nodeId].type === 'junction') return;
            const src = $('#source'), dst = $('#destination');
            if (!src.value || (src.value && dst.value && src.value !== nodeId && dst.value !== nodeId)) {
                dst.value = nodeId;
            } else {
                src.value = nodeId;
            }
            findRoute({ speakResult: false, logUsage: true });
        });

        $('#safety-close-btn').addEventListener('click', () => $('#safety-alert-overlay').classList.add('hidden'));
        $('#safety-adjust-btn').addEventListener('click', () => $('#safety-alert-overlay').classList.add('hidden'));

        // Report barrier controls
        $('#btn-open-wc-report').addEventListener('click', openReportModal);
        $('#btn-wc-report-cancel').addEventListener('click', () => $('#wc-report-modal').classList.add('hidden'));
        $('#btn-wc-report-submit').addEventListener('click', submitWheelchairBarrierReport);
        $('#btn-wc-sample-photo').addEventListener('click', () => {
            pendingReportPhotoDataUrl = createSampleLiftPhotoDataUrl();
            const prev = $('#wc-report-photo-preview');
            prev.src = pendingReportPhotoDataUrl;
            prev.style.display = 'block';
        });
        $('#wc-report-photo').addEventListener('change', ev => {
            const file = ev.target.files && ev.target.files[0];
            if (!file) return;
            const reader = new FileReader();
            reader.onload = () => {
                pendingReportPhotoDataUrl = reader.result;
                const prev = $('#wc-report-photo-preview');
                prev.src = pendingReportPhotoDataUrl;
                prev.style.display = 'block';
                ev.target.value = '';
            };
            reader.readAsDataURL(file);
        });

        // Onboarding controls
        $('#btn-replay-tutorial').addEventListener('click', () => openOnboarding(0));
        $('#btn-ob-skip').addEventListener('click', closeOnboarding);
        $('#btn-ob-prev').addEventListener('click', () => { obStepIdx--; renderOnboardingSlide(); });
        $('#btn-ob-next').addEventListener('click', () => {
            const steps = I18n.t('obSteps') || I18n.DICT.en.obSteps;
            if (obStepIdx >= steps.length - 1) closeOnboarding();
            else { obStepIdx++; renderOnboardingSlide(); }
        });
        $('#btn-ob-speak').addEventListener('click', () => {
            const steps = I18n.t('obSteps') || I18n.DICT.en.obSteps;
            const st = steps[obStepIdx];
            if (st) I18n.speakText(`${st.title}. ${st.body}`, I18n.getLang());
        });

        window.addEventListener('storage', () => syncCampusState(true));
        setInterval(() => syncCampusState(true), 2000);
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
    else init();
})();
