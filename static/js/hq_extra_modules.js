// ===== Extracted from index.html (Lines 12470 - 12956) =====
  let activeLoanWaiverState = null;

  function buildWaiverFingerprint() {
    const custId = String(activeCustomer?.id || '');
    const schemeVal = String(document.getElementById('scheme_name')?.value || currentSelectedScheme?.scheme_name || '').trim();
    const loanNoVal = String(document.getElementById('loan_no')?.value || '').trim();
    const itemsSig = (Array.isArray(ornamentList) ? ornamentList : [])
      .map(it => [
        String(it.item_type || '').trim().toLowerCase(),
        String(parseInt(it.item_count || 1, 10)),
        Number(parseFloat(it.gross_weight || 0) || 0).toFixed(3),
        Number(parseFloat(it.net_weight || 0) || 0).toFixed(3),
        String(it.purity || '').trim().toUpperCase()
      ].join('|'))
      .join('~');

    return `${custId}::${schemeVal}::${loanNoVal}::${itemsSig}`;
  }

  function revokeLoanWaiverWithAlert(reasonMsg) {
    if (!activeLoanWaiverState) return;
    activeLoanWaiverState = null;
    if (typeof window.currentActiveExemptionStatus !== 'undefined') {
      window.currentActiveExemptionStatus = 'NONE';
    }
    syncLoanCartActionButton();
    if (reasonMsg) {
      alert(`⚠️ ${reasonMsg} — முந்தைய LTV Waiver தானாகவே ரத்து செய்யப்பட்டது!`);
    }
  }

  function clearLoanWaiverSilent() {
    activeLoanWaiverState = null;
    if (typeof window.currentActiveExemptionStatus !== 'undefined') {
      window.currentActiveExemptionStatus = 'NONE';
    }
    syncLoanCartActionButton();
  }

  function validateWaiverStillMatches() {
    if (!activeLoanWaiverState || activeLoanWaiverState.used === true) return false;
    const capAmt = parseFloat(activeLoanWaiverState.approved_loan_amount || 0);
    if (capAmt <= 0) {
      clearLoanWaiverSilent();
      return false;
    }

    const currCustId = String(activeCustomer?.id || '');
    if (activeLoanWaiverState.customer_id && currCustId !== String(activeLoanWaiverState.customer_id)) {
      clearLoanWaiverSilent();
      return false;
    }

    const nowFingerprint = buildWaiverFingerprint();
    if (activeLoanWaiverState.fingerprint && nowFingerprint !== activeLoanWaiverState.fingerprint) {
      revokeLoanWaiverWithAlert("வாடிக்கையாளர் / திட்டம் / நகை விவரம் / நகைக்கடன் எண் மாற்றப்பட்டுள்ளது");
      return false;
    }

    return true;
  }

  function getEffectiveLtvLimit() {
    let baseLim = (typeof maxEligibleLoanAmount !== 'undefined') ? (parseFloat(maxEligibleLoanAmount) || 0) : 0;
    const mktVal = (typeof totalGoldMarketValue !== 'undefined') ? (parseFloat(totalGoldMarketValue) || 0) : 0;
    const sch = (typeof currentSelectedScheme !== 'undefined' && currentSelectedScheme) ? currentSelectedScheme : null;

    if (baseLim <= 0 && mktVal > 0 && sch) {
      const ltvPct = parseFloat(sch.max_ltv_percentage ?? sch.ltv_percentage ?? sch.ltv ?? 0);
      if (ltvPct > 0) {
        baseLim = Math.round((mktVal * ltvPct) / 100);
      }
    }
    return baseLim;
  }

  function getActiveLoanCeiling() {
    if (validateWaiverStillMatches()) {
      return {
        hasWaiver: true,
        ceiling: parseFloat(activeLoanWaiverState.approved_loan_amount || 0)
      };
    }
    return {
      hasWaiver: false,
      ceiling: getEffectiveLtvLimit()
    };
  }

  function syncLoanCartActionButton() {
    const loanInput = document.getElementById('loan_amount');
    const addCartBtn = document.getElementById('btnAddToCart');
    if (!loanInput || !addCartBtn) return;

    addCartBtn.disabled = false;
    addCartBtn.removeAttribute('disabled');
    addCartBtn.style.opacity = '1';
    addCartBtn.style.pointerEvents = 'auto';
    addCartBtn.style.cursor = 'pointer';

    const amt = parseFloat(loanInput.value) || 0;
    const { hasWaiver, ceiling } = getActiveLoanCeiling();

    if (hasWaiver) {
      addCartBtn.innerText = `கூடையில் சேர் (Waiver அனுமதி: ₹${ceiling.toLocaleString('en-IN')}) 🛒`;
    } else if (ceiling > 0 && amt > ceiling + 0.01) {
      addCartBtn.innerText = "🛡️ கூடுதல் கடன் HQ ஒப்புதல் கேள் & Hold";
    } else {
      addCartBtn.innerText = "கூடையில் சேர் (Add to Cart) 🛒";
    }
  }

  const _origSelectCustForWaiver = typeof selectCustomer === 'function' ? selectCustomer : null;
  if (_origSelectCustForWaiver) {
    selectCustomer = async function(cust) {
      clearLoanWaiverSilent();
      return _origSelectCustForWaiver.apply(this, arguments);
    };
  }

  const _origResetCustForWaiver = typeof resetCustomer === 'function' ? resetCustomer : null;
  if (_origResetCustForWaiver) {
    resetCustomer = function() {
      clearLoanWaiverSilent();
      return _origResetCustForWaiver.apply(this, arguments);
    };
  }

  const _origHoldDraftForWaiver = typeof holdCurrentCustomerDraft === 'function' ? holdCurrentCustomerDraft : null;
  if (_origHoldDraftForWaiver) {
    holdCurrentCustomerDraft = function() {
      clearLoanWaiverSilent();
      return _origHoldDraftForWaiver.apply(this, arguments);
    };
  }

  const _origAddOrnForWaiver = typeof addOrnamentToTable === 'function' ? addOrnamentToTable : null;
  if (_origAddOrnForWaiver) {
    addOrnamentToTable = function() {
      const res = _origAddOrnForWaiver.apply(this, arguments);
      validateWaiverStillMatches();
      syncLoanCartActionButton();
      return res;
    };
  }

  const _origRemOrnForWaiver = typeof removeOrnament === 'function' ? removeOrnament : null;
  if (_origRemOrnForWaiver) {
    removeOrnament = function() {
      const res = _origRemOrnForWaiver.apply(this, arguments);
      validateWaiverStillMatches();
      syncLoanCartActionButton();
      return res;
    };
  }

  document.getElementById('scheme_name')?.addEventListener('change', function() {
    if (activeLoanWaiverState) {
      validateWaiverStillMatches();
    }
    setTimeout(syncLoanCartActionButton, 50);
  });

  ['item_type', 'item_count', 'item_gross', 'item_net', 'item_purity', 'loan_no'].forEach(id => {
    const el = document.getElementById(id);
    if (el) {
      el.addEventListener('change', () => {
        if (activeLoanWaiverState) validateWaiverStillMatches();
        syncLoanCartActionButton();
      });
    }
  });

  document.getElementById('loan_amount')?.addEventListener('input', function() {
    if (typeof recalculatePledgeCharge === 'function') recalculatePledgeCharge();
    syncLoanCartActionButton();
  });

  document.addEventListener('click', function(ev) {
    const btn = ev.target.closest('#btnAddToCart');
    if (!btn) return;

    const loanInput = document.getElementById('loan_amount');
    const amt = parseFloat(loanInput?.value) || 0;
    const { hasWaiver, ceiling } = getActiveLoanCeiling();

    if (ceiling > 0 && amt > ceiling + 0.01) {
      ev.preventDefault();
      ev.stopImmediatePropagation();

      if (hasWaiver) {
        alert(`⚠️ இந்தத் திட்டத்திற்கான Waiver உச்ச வரம்பு ₹${ceiling.toLocaleString('en-IN')} மட்டுமே! அதற்கு மேல் கூடையில் சேர்க்க முடியாது.`);
        if (loanInput) {
          loanInput.value = ceiling;
          if (typeof recalculatePledgeCharge === 'function') recalculatePledgeCharge();
        }
        syncLoanCartActionButton();
        return false;
      }

      const goHold = confirm(
        `⚠️ திட்டத்தின்படி அனுமதிக்கப்பட்ட அதிகபட்ச கடன் (LTV) தொகை ₹${ceiling.toLocaleString('en-IN', { minimumFractionDigits: 2 })} மட்டுமே!\n` +
        `நீங்கள் உள்ளிட்ட தொகை: ₹${amt.toLocaleString('en-IN', { minimumFractionDigits: 2 })}\n\n` +
        `கூடுதல் கடன் தொகைக்குத் தலைமையக ஒப்புதல் கோரி Hold செய்யவா?`
      );
      syncLoanCartActionButton();

      if (goHold && typeof requestLoanDeviationAndHold === 'function') {
        requestLoanDeviationAndHold();
      }
      return false;
    }

    if (hasWaiver) {
      setTimeout(clearLoanWaiverSilent, 500);
    }
  }, true);

  async function requestLoanDeviationAndHold() {
    if (!activeCustomer || !activeCustomer.id) return alert("⚠️ வாடிக்கையாளரைத் தேர்ந்தெடுக்கவும்.");
    if (!Array.isArray(ornamentList) || ornamentList.length === 0) return alert("⚠️ குறைந்தது ஒரு நகையாவது சேர்க்கவும்.");

    const ornamentInput = document.getElementById('ornament_photo_input');
    if (!ornamentInput || !ornamentInput.files || !ornamentInput.files[0]) {
      return alert("📸 தலைமையகம் சரிபார்க்க நகையின் புகைப்படத்தைக் கட்டாயம் இணைக்கவும்!");
    }

    const reqAmt = parseFloat(document.getElementById('loan_amount')?.value) || 0;
    const { ceiling } = getActiveLoanCeiling();
    if (reqAmt <= 0 || (ceiling > 0 && reqAmt <= ceiling + 0.01)) {
      return alert("⚠️ திட்ட வரம்பை விடக் கூடுதல் கடன் தொகையை உள்ளிடவும்.");
    }

    const extraAmt = reqAmt - ceiling;
    const totNet = ornamentList.reduce((s, x) => s + (parseFloat(x.net_weight) || 0), 0);
    const totGross = ornamentList.reduce((s, x) => s + (parseFloat(x.gross_weight) || 0), 0);
    const extraPerGram = totNet > 0 ? (extraAmt / totNet) : 0;
    const schemeVal = String(document.getElementById('scheme_name')?.value || currentSelectedScheme?.scheme_name || '').trim();
    const loanNoVal = String(document.getElementById('loan_no')?.value || '').trim();

    const reason = prompt(
      `கூடுதல் கடன் கோருவதற்கான காரணத்தை உள்ளிடவும்:\n` +
      `(திட்டம்: ${schemeVal || '-'} | கடன் எண்: ${loanNoVal || '-'} | LTV வரம்பு: ₹${ceiling.toLocaleString('en-IN')} | கேட்டது: ₹${reqAmt.toLocaleString('en-IN')})`
    );
    if (!reason || !reason.trim()) return;

    if (typeof ensureActiveVisitId === 'function') await ensureActiveVisitId();
    const photoBase64 = await readFileAsBase64(ornamentInput);
    const custId = activeCustomer.id;

    const payload = {
      customer_id: custId,
      branch_id: parseInt(document.getElementById('active_branch_id')?.value) || 1,
      visit_id: activeVisitId,
      loan_no: loanNoVal,
      scheme_name: schemeVal,
      total_gross_weight: totGross,
      total_net_weight: totNet,
      gold_market_value: totalGoldMarketValue || 0,
      eligible_loan_amount: ceiling,
      requested_loan_amount: reqAmt,
      extra_per_gram: Number(extraPerGram.toFixed(2)),
      ornaments: ornamentList,
      ornament_photo: photoBase64,
      reason: reason.trim(),
      requested_by: currentUser?.id || 1
    };

    const res = await fetch('/api/loan/request-deviation', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const out = await res.json();
    if (!res.ok) return alert("❌ பிழை: " + (out.detail || "கோரிக்கை அனுப்ப முடியவில்லை"));

    const devId = out.data?.id || null;
    alert("✅ கூடுதல் கடன் ஒப்புதல் கோரிக்கை தலைமையகத்திற்கு அனுப்பப்பட்டது!\nவாடிக்கையாளர் கணக்கு Hold செய்யப்படுகிறது.");

    holdCurrentCustomerDraft("WAITING_HQ");
    let drafts = JSON.parse(localStorage.getItem('counter_held_drafts') || "[]");
    drafts = drafts.map(d => d.customer.id === custId ? { ...d, loan_deviation_id: devId, waiver_scheme_name: schemeVal } : d);
    localStorage.setItem('counter_held_drafts', JSON.stringify(drafts));
    if (typeof renderHeldDraftsBar === 'function') renderHeldDraftsBar();
  }

  const _origRestoreForWaiver = typeof restoreCustomerDraft === 'function' ? restoreCustomerDraft : null;
  if (_origRestoreForWaiver) {
    restoreCustomerDraft = function(customerId) {
      let drafts = JSON.parse(localStorage.getItem('counter_held_drafts') || "[]");
      const target = drafts.find(d => String(d.customer?.id) === String(customerId));

      _origRestoreForWaiver.apply(this, arguments);

      if (target && (target.exemption_status === 'APPROVED' || target.approved_deviation)) {
        const dev = target.approved_deviation || {};
        const approvedAmt = parseFloat(dev.approved_loan_amount || dev.requested_loan_amount || target?.cart?.[0]?.debit || 0);
        const waiverScheme = String(dev.scheme_name || target.waiver_scheme_name || '').trim();

        if (Array.isArray(dev.ornaments_json) && dev.ornaments_json.length > 0 && typeof ornamentList !== 'undefined') {
          ornamentList = dev.ornaments_json;
          if (typeof renderOrnamentsTable === 'function') renderOrnamentsTable();
          if (typeof calculateEligibleLoanAmount === 'function') calculateEligibleLoanAmount();
        }

        const schemeSel = document.getElementById('scheme_name');
        if (schemeSel && Array.isArray(schemesCache) && schemesCache.length > 0 && waiverScheme) {
          const matchedSch = schemesCache.find(s => s.scheme_name === waiverScheme || s.scheme_code === waiverScheme);
          if (matchedSch) {
            currentSelectedScheme = matchedSch;
            if ([...schemeSel.options].some(o => o.value === matchedSch.scheme_name)) {
              schemeSel.value = matchedSch.scheme_name;
            }
          }
        }

        if (dev.loan_no) {
          const loanNoEl = document.getElementById('loan_no');
          if (loanNoEl && !loanNoEl.value) loanNoEl.value = dev.loan_no;
        }

        const loanInput = document.getElementById('loan_amount');
        if (loanInput && approvedAmt > 0) {
          loanInput.value = approvedAmt;
          loanInput.readOnly = false;
        }
        if (typeof recalculatePledgeCharge === 'function') recalculatePledgeCharge();

        activeLoanWaiverState = {
          status: 'APPROVED',
          customer_id: String(activeCustomer?.id || target.customer?.id || ''),
          approved_loan_amount: approvedAmt,
          scheme_name: waiverScheme,
          fingerprint: buildWaiverFingerprint(),
          used: false
        };

        if (typeof isDraftLocked !== 'undefined') isDraftLocked = false;
        const pawnSec = document.getElementById('pawnFormSection');
        if (pawnSec) {
          pawnSec.style.opacity = '1';
          pawnSec.style.pointerEvents = 'auto';
          pawnSec.querySelectorAll('input, select, button, textarea').forEach(el => {
            if (el.id !== 'loan_no' && el.id !== 'charges_amount') {
              el.disabled = false;
              el.removeAttribute('disabled');
            }
          });
        }

        syncLoanCartActionButton();
      } else {
        clearLoanWaiverSilent();
      }
    };
  }

  async function pollLoanDeviationApprovalsOnce() {
    let drafts = JSON.parse(localStorage.getItem('counter_held_drafts') || "[]");
    let changed = false;

    for (let d of drafts) {
      if (d.exemption_status === 'WAITING_HQ' && d.loan_deviation_id) {
        try {
          const r = await fetch(`/api/loan/deviation-status/${d.loan_deviation_id}?t=` + Date.now());
          if (r.ok) {
            const out = await r.json();
            const st = out.data?.status;
            if (st === 'APPROVED') {
              d.exemption_status = 'APPROVED';
              d.approved_deviation = out.data;
              changed = true;
            } else if (st === 'REJECTED') {
              d.exemption_status = 'NONE';
              d.loan_deviation_id = null;
              changed = true;
            }
          }
        } catch (e) {}
      }
    }

    if (changed) {
      localStorage.setItem('counter_held_drafts', JSON.stringify(drafts));
      if (typeof renderHeldDraftsBar === 'function') renderHeldDraftsBar();
    }
  }

  setInterval(pollLoanDeviationApprovalsOnce, 6000);
  document.addEventListener('DOMContentLoaded', () => setTimeout(pollLoanDeviationApprovalsOnce, 1500));

  async function loadPendingLoanDeviationsHQ() {
    const tbody = document.getElementById('hqLoanDeviationTableBody');
    if (!tbody) return;
    try {
      const res = await fetch('/api/hq/pending-loan-deviations?t=' + Date.now());
      const out = await res.json();
      const list = out.data || [];
      if (list.length === 0) {
        tbody.innerHTML = `<tr><td colspan="5" class="p-4 text-center text-slate-400 font-semibold">கூடுதல் கடன் கோரிக்கைகள் நிலுவையில் இல்லை</td></tr>`;
        return;
      }

      tbody.innerHTML = list.map(d => {
        const itemsText = (Array.isArray(d.ornaments_json) ? d.ornaments_json : [])
          .map(it => `${it.item_type} (${it.item_count} எண்) - Net: <b>${parseFloat(it.net_weight || 0).toFixed(3)}g</b> [${it.purity}]`)
          .join('<br>');

        const elig = parseFloat(d.eligible_loan_amount || 0);
        const req = parseFloat(d.requested_loan_amount || 0);
        const extraPerG = parseFloat(d.extra_per_gram || 0);

        return `
          <tr class="hover:bg-amber-50/40">
            <td class="p-2.5">
              <b class="text-brand-violet">${d.branch_name}</b> | <span class="font-mono font-bold">${d.loan_no || '-'}</span><br>
              <b class="text-slate-900">${d.customer_name}</b> (${d.customer_mobile})<br>
              <span class="text-[10px] text-slate-500">திட்டம்: <b>${d.scheme_name || '-'}</b> | கேட்டவர்: ${d.requested_by_name}</span>
            </td>
            <td class="p-2.5 text-[11px]">
              <div class="flex items-start gap-2">
                ${d.ornament_photo ? `<img src="${d.ornament_photo}" onclick="viewOrnamentPhoto('${d.ornament_photo}', '${d.loan_no || ''}')" class="w-14 h-14 rounded-xl object-cover border-2 border-brand-gold cursor-pointer shrink-0" title="பெரிதாகப் பார்க்க">` : ''}
                <div>
                  ${itemsText || '-'}<br>
                  <span class="text-slate-500">மொத்த நிகர எடை: <b>${parseFloat(d.total_net_weight || 0).toFixed(3)}g</b> | மதிப்பு: ₹${parseFloat(d.gold_market_value || 0).toLocaleString('en-IN')}</span><br>
                  <span class="text-rose-700 font-bold">காரணம்: ${d.reason || '-'}</span>
                </div>
              </div>
            </td>
            <td class="p-2.5 font-mono text-[11px]">
              தகுதி (LTV): <b class="text-emerald-700">₹${elig.toLocaleString('en-IN')}</b><br>
              கிளை கேட்டது: <b class="text-rose-600">₹${req.toLocaleString('en-IN')}</b><br>
              <span class="text-purple-900 font-bold">(+₹${extraPerG.toFixed(2)} / கிராம்)</span>
            </td>
            <td class="p-2.5">
              <input type="number" id="hq_dev_amt_${d.id}" value="${req}" class="w-32 border-2 border-amber-400 p-1.5 rounded-xl font-mono font-black text-emerald-800 bg-yellow-50">
              <span class="block text-[10px] text-slate-500 mt-0.5">விரும்பிய தொகையை மாற்றலாம்</span>
            </td>
            <td class="p-2.5 text-center space-y-1 whitespace-nowrap">
              <button type="button" onclick="actionLoanDeviationHQ(${d.id}, 'APPROVE')" style="background-color:#059669;color:#fff;" class="px-3 py-1.5 rounded-xl font-black text-xs shadow block mx-auto cursor-pointer">✓ ஒப்புதல் (Approve)</button>
              <button type="button" onclick="actionLoanDeviationHQ(${d.id}, 'REJECT')" style="background-color:#dc2626;color:#fff;" class="px-3 py-1 rounded-xl font-bold text-xs shadow block mx-auto cursor-pointer">✕ நிராகரி</button>
            </td>
          </tr>
        `;
      }).join('');
    } catch (e) {
      console.error("Load deviations error:", e);
    }
  }

  async function actionLoanDeviationHQ(devId, action) {
    const editedAmt = parseFloat(document.getElementById(`hq_dev_amt_${devId}`)?.value) || 0;
    if (action === 'APPROVE' && editedAmt <= 0) {
      return alert("⚠️ சரியான அனுமதிக்கும் கடன் தொகையை உள்ளிடவும்!");
    }
    const confirmMsg = action === 'APPROVE'
      ? `இந்தக் கூடுதல் கடனுக்கு ₹${editedAmt.toLocaleString('en-IN')} தொகையை ஒப்புதல் அளிக்கவா?`
      : "இந்தக் கூடுதல் கடன் கோரிக்கையை நிராகரிக்கவா?";
    if (!confirm(confirmMsg)) return;

    const res = await fetch('/api/hq/approve-loan-deviation', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        deviation_id: devId,
        action: action,
        approved_loan_amount: editedAmt,
        admin_id: currentUser?.id || 1
      })
    });
    const out = await res.json();
    if (res.ok) {
      alert("✅ " + out.message);
      loadPendingLoanDeviationsHQ();
    } else {
      alert("❌ பிழை: " + (out.detail || "செயல்பாடு தோல்வியடைந்தது"));
    }
  }

  document.addEventListener('click', (e) => {
    const btn = e.target.closest('button');
    if (btn && (btn.innerText.includes('தலைமையக ஒப்புதல்கள்') || btn.innerText.includes('புதுப்பி'))) {
      setTimeout(loadPendingLoanDeviationsHQ, 400);
    }
  });

// ===== Extracted from index.html (Lines 12957 - 13125) =====
  // ✅ முழுப் பக்கம் ரீபிரஸ் ஆனாலும் எந்தப் படிவமும் பூட்டப்படாமல் (Unlock) வைத்திருக்கும் பாதுகாப்பு
  function forceUnlockAllCounterFormsAfterRefresh() {
    if (typeof isDraftLocked !== 'undefined') {
      isDraftLocked = false;
    }

    try {
      const rawSess = localStorage.getItem('active_counter_session');
      if (rawSess) {
        const parsedSess = JSON.parse(rawSess);
        if (parsedSess && parsedSess.is_locked) {
          parsedSess.is_locked = false;
          localStorage.setItem('active_counter_session', JSON.stringify(parsedSess));
        }
      }
    } catch (e) {}

    const formIds = [
      'pawnFormSection',
      'goldPurchaseFormSection',
      'goldSalesFormSection',
      'gssFormSection',
      'rdFormSection',
      'siFormSection',
      'customerActiveLoansSection'
    ];

    formIds.forEach(secId => {
      const sec = document.getElementById(secId);
      if (!sec) return;
      sec.style.opacity = '1';
      sec.style.pointerEvents = 'auto';
      sec.querySelectorAll('input, select, button, textarea').forEach(el => {
        if (el.id !== 'loan_no' && el.id !== 'charges_amount' && el.id !== 'gp_no' && el.id !== 'gs_no') {
          el.disabled = false;
          el.removeAttribute('disabled');
        }
      });
    });

    const resetBtn = document.getElementById('btnResetCustomer');
    if (resetBtn) {
      resetBtn.disabled = false;
      resetBtn.removeAttribute('disabled');
      resetBtn.style.opacity = '1';
      resetBtn.style.cursor = 'pointer';
    }

    const statusBadge = document.getElementById('pawnStatusBadge');
    if (statusBadge && statusBadge.innerText.includes('லாக்')) {
      statusBadge.innerText = 'படிவம்';
      statusBadge.className = 'text-xs bg-purple-100 text-brand-violet px-2.5 py-0.5 rounded-lg font-bold';
    }

    if (typeof syncLoanCartActionButton === 'function') {
      syncLoanCartActionButton();
    }
  }

  const _origToggleDraftLockFn = typeof toggleDraftLockMode === 'function' ? toggleDraftLockMode : null;
  if (_origToggleDraftLockFn) {
    toggleDraftLockMode = function(lock) {
      // பக்கம் புதிதாக ரீபிரஸ் ஆகும்போது தவறுதலாக true எனப் பூட்டுவதைத் தடுத்தல்
      if (lock === true && window._justRefreshedPage) {
        return _origToggleDraftLockFn.call(this, false);
      }
      return _origToggleDraftLockFn.apply(this, arguments);
    };
  }

  window._justRefreshedPage = true;
  document.addEventListener('DOMContentLoaded', () => {
    forceUnlockAllCounterFormsAfterRefresh();
    setTimeout(forceUnlockAllCounterFormsAfterRefresh, 600);
    setTimeout(forceUnlockAllCounterFormsAfterRefresh, 1800);
    setTimeout(() => { window._justRefreshedPage = false; }, 2500);
  });
  // ✅ Waiver ஒப்புதல் வாங்கி வருகையைத் திறந்த பிறகு, நகை அட்டவணை டிலீட் (✕) மற்றும் அனைத்து நடவடிக்கைப் படிவங்களையும் (GP, GS, GSS, RD, SI, Loans) முழுமையாகத் திறந்து வைத்தல்
  function unlockAllCounterActionsAndOrnaments() {
    if (typeof isDraftLocked !== 'undefined') {
      isDraftLocked = false;
    }

    const allSecIds = [
      'pawnFormSection',
      'goldPurchaseFormSection',
      'goldSalesFormSection',
      'gssFormSection',
      'rdFormSection',
      'siFormSection',
      'customerActiveLoansSection'
    ];

    allSecIds.forEach(secId => {
      const sec = document.getElementById(secId);
      if (!sec) return;
      sec.style.opacity = '1';
      sec.style.pointerEvents = 'auto';
      sec.querySelectorAll('input, select, button, textarea').forEach(el => {
        if (el.id !== 'loan_no' && el.id !== 'charges_amount' && el.id !== 'gp_no' && el.id !== 'gs_no') {
          el.disabled = false;
          el.removeAttribute('disabled');
        }
      });
    });

    const resetBtn = document.getElementById('btnResetCustomer');
    if (resetBtn) {
      resetBtn.disabled = false;
      resetBtn.removeAttribute('disabled');
      resetBtn.style.opacity = '1';
      resetBtn.style.cursor = 'pointer';
    }

    const undoBtn = document.getElementById('btnUndoCart');
    if (undoBtn && Array.isArray(cartItems) && cartItems.length > 0) {
      undoBtn.classList.remove('hidden');
    }

    const statusBadge = document.getElementById('pawnStatusBadge');
    if (statusBadge) {
      statusBadge.innerText = 'படிவம்';
      statusBadge.className = 'text-xs bg-purple-100 text-brand-violet px-2.5 py-0.5 rounded-lg font-bold';
    }

    // 🔒 பூட்டு ஐகானுக்குப் பதிலாக ✕ டிலீட் பட்டன் தெரிய நகை அட்டவணையை மீண்டும் வரைதல்
    if (typeof renderOrnamentsTable === 'function') {
      renderOrnamentsTable();
    }
    if (typeof syncLoanCartActionButton === 'function') {
      syncLoanCartActionButton();
    }
  }

  // restoreCustomerDraft முடிந்தவுடன் எல்லாப் படிவங்களையும் நகை டிலீட் பட்டனையும் திறந்து விடுதல்
  const _origRestoreAfterWaiverUnlock = typeof restoreCustomerDraft === 'function' ? restoreCustomerDraft : null;
  if (_origRestoreAfterWaiverUnlock) {
    restoreCustomerDraft = function(customerId) {
      const res = _origRestoreAfterWaiverUnlock.apply(this, arguments);
      // OTP விலக்கு / வங்கி ஒப்புதல் இல்லாத சாதாரண Hold அல்லது LTV Waiver ஒப்புதல் வருகைகளை முழுமையாகத் திறத்தல்
      const isOtpOrBankApproved = (
        window.currentActiveExemptionStatus === 'APPROVED' ||
        window.currentActiveExemptionStatus === 'BANK_APPROVED' ||
        window.currentActiveBankStatus === 'APPROVED'
      ) && !activeLoanWaiverState;

      if (!isOtpOrBankApproved) {
        unlockAllCounterActionsAndOrnaments();
      }
      return res;
    };
  }

  // நகை அட்டவணையில் ✕ அழுத்தி நகையை நீக்கியவுடன் பழைய Waiver உடனடியாக ரத்தாகும்படி இணைத்தல்
  const _origRemoveOrnamentCheckWaiver = typeof removeOrnament === 'function' ? removeOrnament : null;
  if (_origRemoveOrnamentCheckWaiver) {
    removeOrnament = function(idx) {
      const res = _origRemoveOrnamentCheckWaiver.apply(this, arguments);
      if (typeof validateWaiverStillMatches === 'function') {
        validateWaiverStillMatches();
      }
      if (typeof syncLoanCartActionButton === 'function') {
        syncLoanCartActionButton();
      }
      return res;
    };
  }

// ===== Extracted from index.html (Lines 13126 - 13330) =====
  (function enableFullEnglishUI() {
    if (window._fullEnglishUiEnabled) return;
    window._fullEnglishUiEnabled = true;

    document.documentElement.lang = 'en';
    document.title = 'Muthusise Gold - Branch & HQ System';

    const PHRASE_MAP = [
      // Brand & Header
      ['முத்துசைஸ் கோல்டு கம்பெனி', 'Muthusise Gold Company'],
      ['முத்துசைஸ் கோல்டு - கிளை & தலைமையக அமைப்பு', 'Muthusise Gold - Branch & HQ System'],
      ['கிளை & தலைமையக பணியாளர் உள்நுழைவு', 'Branch & HQ Staff Sign In'],
      ['பயனர் பெயர் (Username)', 'Username'],
      ['கடவுச்சொல் (Password)', 'Password'],
      ['உள்நுழைக (Sign In)', 'Sign In'],
      ['பணியாளர்:', 'Staff:'],
      ['பங்கு:', 'Role:'],
      ['கிளை:', 'Branch:'],
      ['வெளியேறு', 'Logout'],

      // Top Navigation
      ['கவுண்ட்டர்', 'Counter'],
      ['தலைமையக ஒப்புதல்கள்', 'HQ Approvals'],
      ['அகத்தணிக்கை (Audit)', 'Internal Audit'],
      ['நிர்வாகம்', 'Admin'],

      // Date & Counter Toolbar
      ['பரிவர்த்தனை தேதி:', 'Transaction Date:'],
      ['நிலை அறியப்படுகிறது...', 'Checking status...'],
      ['திறக்கப்பட்டுள்ளது (பரிவர்த்தனைக்குத் தயார்)', 'Open (Ready for Transactions)'],
      ['மூடப்பட்டுள்ளது', 'Closed'],
      ['இறுதி இருப்பு:', 'Closing Balance:'],
      ['அன்றைய நடவடிக்கைகள்', 'Day Summary'],
      ['செலவுப் பதிவு (Expense)', 'Expenses'],
      ['உள்-பணப் பரிமாற்றம்', 'Treasury Transfer'],
      ['GP நகை இருப்பு (Send to HQ)', 'GP Stock (Send to HQ)'],
      ['நகை பாக்கெட் & லாக்கர்', 'Packet & Vault'],
      ['ஆவண இணைப்பு & தணிக்கை', 'Audit Docs'],
      ['மாலை கணக்கு முடிவு (Day Close)', 'Day Close'],

      // Pending / Rejected HQ Banner & Held Drafts
      ['தலைமையக ஒப்புதல் நிலுவை (Pending HQ Approval — மாலை கணக்கு முடிக்க இவை ஒப்புதல் பெற வேண்டும்):', 'Pending HQ Approval (Required before Day Close):'],
      ['தலைமையகத்தால் நிராகரிக்கப்பட்டவை (Rejected — இவை அன்றைய நடவடிக்கையில் சேராது):', 'Rejected by HQ (Excluded from Day Book):'],
      ['நிறுத்தி வைக்கப்பட்ட வாடிக்கையாளர்கள்:', 'Held Customers:'],
      ['கிளிக் செய்து பரிவர்த்தனையை முடிக்கலாம்', 'Click to resume transaction'],
      ['புதுப்பி', 'Refresh'],

      // Customer Search & Active Customer Card
      ['வாடிக்கையாளர் மொபைல் எண் அல்லது பெயர் உள்ளிடவும்...', 'Enter customer mobile number or name...'],
      ['தேடு', 'Search'],
      ['+ புதிய முழு KYC', '+ New Full KYC'],
      ['நடப்பு வாடிக்கையாளர்', 'Active Customer'],
      ['மொபைல்:', 'Mobile:'],
      ['உறவு:', 'Relation:'],
      ['சான்று:', 'ID Proof:'],
      ['முகவரி:', 'Address:'],
      ['முகவரி இல்லை', 'No address'],
      ['நிறுத்தி வை (Hold)', 'Hold'],
      ['சுயவிவர மாற்றம்', 'Update Profile'],
      ['முடி / மாற்று', 'Reset / Switch'],

      // Quick Action Panels
      ['தேவையான நடவடிக்கையைத் தேர்ந்தெடுக்கவும் (Select Action):', 'Select Action:'],
      ['தேர்வு செய்த படிவம் மட்டும் கீழே திறக்கும்', 'Selected panel opens below'],
      ['நடப்புக் கடன்கள்', 'Active Loans'],
      ['புதிய அடகு (Pawn)', 'New Pawn'],
      ['நகை வாங்குதல் (GP)', 'Gold Purchase (GP)'],
      ['நகை விற்பனை (GS)', 'Gold Sales (GS)'],
      ['நகை சேமிப்பு (GSS)', 'Gold Savings (GSS)'],
      ['தொடர்வைப்பு (RD)', 'Recurring Deposit (RD)'],
      ['முதலீடு (SI/FD)', 'Investment (SI/FD)'],

      // Active Loans & New Pawn Form
      ['நடப்பில் உள்ள அடமானக் கடன்கள் (Active Loans)', 'Active Gold Loans'],
      ['நடப்புக் கடன்கள் ஏற்றப்படுகின்றன...', 'Loading active loans...'],
      ['நிலுவை அசல்:', 'Principal Balance:'],
      ['தேதி:', 'Date:'],
      ['நகை விபரங்கள்:', 'Ornaments:'],
      ['எண்ணிக்கை', 'Pcs'],
      ['மொத்த எடை:', 'Gross Wt:'],
      ['நிகர எடை:', 'Net Wt:'],
      ['+ வட்டி', '+ Interest'],
      ['+ பகுதி அசல்', '+ Part Principal'],
      ['+ கடன் முடிவு', '+ Close Loan'],
      ['புதிய நகைக்கடன் அடகு (New Loan Entry)', 'New Gold Loan (Pawn Entry)'],
      ['படிவம்', 'Form'],
      ['தொடர் நகைக்கடன் எண் (Auto)', 'Loan No (Auto)'],
      ['நகைக்கடன் திட்டம் (Schemes)', 'Loan Scheme'],
      ['நகையின் விவரங்கள்:', 'Ornament Details:'],
      ['வகை (Ring, Chain)', 'Type (Ring, Chain)'],
      ['மொத்த எடை', 'Gross Wt'],
      ['நிகர எடை', 'Net Wt'],
      ['நகையின் புகைப்படம் (Ornament Photo)', 'Ornament Photo'],
      ['+ நகையைச் சேர்', '+ Add Ornament'],
      ['வகை', 'Type'],
      ['தரம்', 'Purity'],
      ['நீக்கு', 'Remove'],
      ['நகைகள் சேர்க்கப்படவில்லை', 'No ornaments added'],
      ['மொத்த நிகர எடை:', 'Total Net Weight:'],
      ['அன்றைய நகைகளின் சந்தை மதிப்பு:', 'Market Gold Value:'],
      ['திட்டத்தின்படி அனுமதிக்கப்பட்ட கடன் (LTV):', 'Eligible Loan (LTV):'],
      ['கடன் தொகை (₹)', 'Loan Amount (₹)'],
      ['Processing கட்டணம் (₹)', 'Processing Fee (₹)'],
      ['(பூட்டப்பட்டது)', '(Locked)'],
      ['புதிய அடகு வணிக ஆதாரம்:', 'New Pawn Business Source:'],
      ['கூடையில் சேர் (Add to Cart)', 'Add to Cart'],
      ['கூடையில் சேர் (Waiver அனுமதி:', 'Add to Cart (Waiver Limit:'],
      ['கூடுதல் கடன் HQ ஒப்புதல் கேள் & Hold', 'Request HQ Waiver & Hold'],

      // Cart & Checkout
      ['பரிவர்த்தனை கூடை', 'Transaction Cart'],
      ['கடைசியை நீக்கு', 'Undo Last'],
      ['கூடை காலியாக உள்ளது', 'Cart is empty'],
      ['நாம் தர வேண்டியது (-):', 'Payable to Customer (-):'],
      ['நாம் பெறுவது (+):', 'Receivable from Customer (+):'],
      ['நிகர தீர்வு:', 'Net Settlement:'],
      ['(நிறுவனம் வாடிக்கையாளருக்கு வழங்க வேண்டிய தொகை)', '(Company pays customer)'],
      ['(வாடிக்கையாளர் நிறுவனத்திற்குச் செலுத்த வேண்டிய தொகை)', '(Customer pays company)'],
      ['பணம் செலுத்துதல் / நிறைவு (Checkout)', 'Checkout & Settle'],

      // Common Modals & Alerts
      ['மூடு (Close)', 'Close'],
      ['மூடு', 'Close'],
      ['ரத்து', 'Cancel'],
      ['ரத்து செய்', 'Cancel'],
      ['சேமி', 'Save'],
      ['புதுப்பி (Refresh)', 'Refresh'],
      ['அனுமதி', 'Approve'],
      ['நிராகரி', 'Reject'],
      ['சரிபார்க்கப்படுகிறது...', 'Processing...'],
      ['செயல்பாடு நடைபெறுகிறது...', 'Processing request...'],
      ['தயவுசெய்து காத்திருக்கவும், வேறு பட்டன்களை அழுத்த வேண்டாம்', 'Please wait, do not press other buttons']
    ];

    // Sort longest first to avoid partial replacements
    PHRASE_MAP.sort((a, b) => b[0].length - a[0].length);

    function translateText(str) {
      if (typeof str !== 'string' || !str) return str;
      let out = str;
      for (const [ta, en] of PHRASE_MAP) {
        if (out.includes(ta)) {
          out = out.split(ta).join(en);
        }
      }
      return out;
    }

    function translateDomTree(root) {
      if (!root) return;
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null, false);
      let node;
      while ((node = walker.nextNode())) {
        if (node.nodeValue && node.nodeValue.trim()) {
          const nextVal = translateText(node.nodeValue);
          if (nextVal !== node.nodeValue) node.nodeValue = nextVal;
        }
      }
      root.querySelectorAll?.('[placeholder], [title]').forEach(el => {
        if (el.placeholder) el.placeholder = translateText(el.placeholder);
        if (el.title) el.title = translateText(el.title);
      });
    }

    // Wrap native dialogs so alerts/confirms/prompts are in English too
    const origAlert = window.alert.bind(window);
    window.alert = function(msg) {
      return origAlert(translateText(String(msg ?? '')));
    };

    const origConfirm = window.confirm.bind(window);
    window.confirm = function(msg) {
      return origConfirm(translateText(String(msg ?? '')));
    };

    const origPrompt = window.prompt.bind(window);
    window.prompt = function(msg, defVal) {
      return origPrompt(translateText(String(msg ?? '')), translateText(String(defVal ?? '')));
    };

    translateDomTree(document.body);
    setTimeout(() => translateDomTree(document.body), 500);
    setTimeout(() => translateDomTree(document.body), 1500);

    const observer = new MutationObserver(mutations => {
      for (const m of mutations) {
        if (m.type === 'characterData' && m.target?.nodeValue) {
          const t = translateText(m.target.nodeValue);
          if (t !== m.target.nodeValue) m.target.nodeValue = t;
        } else if (m.addedNodes) {
          m.addedNodes.forEach(n => {
            if (n.nodeType === 3) {
              const t = translateText(n.nodeValue);
              if (t !== n.nodeValue) n.nodeValue = t;
            } else if (n.nodeType === 1) {
              translateDomTree(n);
            }
          });
        }
      }
    });
    observer.observe(document.body, { childList: true, subtree: true, characterData: true });
  })();

// ===== Extracted from index.html (Lines 13424 - 13584) =====
  function openCompanyBankPassbookModal() {
    const m = document.getElementById('companyBankPassbookModal');
    if (!m) return;
    m.classList.remove('hidden');
    m.style.display = 'flex';
    loadCompanyBankPassbookData();
  }

  function closeCompanyBankPassbookModal() {
    const m = document.getElementById('companyBankPassbookModal');
    if (m) { m.classList.add('hidden'); m.style.display = 'none'; }
  }

  async function loadCompanyBankPassbookData() {
    const bankId = document.getElementById('cbp_filter_bank')?.value || 0;
    const fDate = document.getElementById('cbp_from_date')?.value || '';
    const tDate = document.getElementById('cbp_to_date')?.value || '';
    const search = document.getElementById('cbp_search')?.value.trim() || '';

    const tbody = document.getElementById('cbpLedgerTbody');
    if (tbody) tbody.innerHTML = `<tr><td colspan="9" class="p-6 text-center text-brand-violet font-bold">Loading bank passbook...</td></tr>`;

    try {
      const res = await fetch(`/api/hq/bank-ledger?company_bank_id=${bankId}&from_date=${fDate}&to_date=${tDate}&search=${encodeURIComponent(search)}&t=${Date.now()}`);
      const out = await res.json();
      if (!res.ok) {
        if (tbody) tbody.innerHTML = `<tr><td colspan="9" class="p-4 text-center text-rose-600 font-bold">❌ ${out.detail || 'Error loading ledger'}</td></tr>`;
        return;
      }

      const banks = out.banks || [];
      const entries = out.entries || [];

      // 1. வங்கி அட்டைகள் (Live Balance Cards)
      const cardsGrid = document.getElementById('cbPassbookCardsGrid');
      if (cardsGrid) {
        if (banks.length === 0) {
          cardsGrid.innerHTML = `<p class="col-span-4 text-center text-slate-400 font-bold">No company bank accounts found. Add them in Admin tab.</p>`;
        } else {
          cardsGrid.innerHTML = banks.map(b => {
            const bal = parseFloat(b.current_balance || 0);
            return `
              <div onclick="document.getElementById('cbp_filter_bank').value='${b.id}'; loadCompanyBankPassbookData();" class="p-3.5 rounded-2xl bg-gradient-to-br from-purple-50 to-amber-50 border-2 border-brand-gold shadow-sm cursor-pointer hover:shadow-md transition">
                <div class="flex justify-between items-center">
                  <span class="font-black text-brand-violet text-sm">${b.bank_name}</span>
                  <span class="px-2 py-0.5 bg-purple-900 text-yellow-300 rounded text-[10px] font-bold">${b.account_type || 'CURRENT'}</span>
                </div>
                <div class="font-mono text-[11px] text-slate-600 mt-0.5">A/C: <b>${b.account_no}</b> (${b.branch_name || '-'})</div>
                <div class="mt-2 pt-1.5 border-t border-amber-200 flex justify-between items-baseline">
                  <span class="text-[10px] font-bold text-slate-500">Live Balance:</span>
                  <span class="text-base font-black font-mono ${bal < 0 ? 'text-rose-600' : 'text-emerald-700'}">₹ ${bal.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</span>
                </div>
              </div>
            `;
          }).join('');
        }
      }

      // 2. Dropdown-களை நிரப்புதல்
      const fSel = document.getElementById('cbp_filter_bank');
      if (fSel && fSel.options.length <= 1 && banks.length > 0) {
        fSel.innerHTML = `<option value="0">All Company Banks</option>` +
          banks.map(b => `<option value="${b.id}">${b.bank_name} (${b.account_no})</option>`).join('');
        fSel.value = String(bankId);
      }
      const eSel = document.getElementById('cbp_entry_bank');
      if (eSel && banks.length > 0) {
        const prev = eSel.value;
        eSel.innerHTML = banks.map(b => `<option value="${b.id}">${b.bank_name} (${b.account_no})</option>`).join('');
        if (prev && banks.some(b => String(b.id) === prev)) eSel.value = prev;
      }

      document.getElementById('cbp_tot_credit').innerText = `₹ ${parseFloat(out.total_credit || 0).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
      document.getElementById('cbp_tot_debit').innerText = `₹ ${parseFloat(out.total_debit || 0).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;

      // 3. பாஸ்புக் வரிகள்
      if (entries.length === 0) {
        tbody.innerHTML = `<tr><td colspan="9" class="p-6 text-center text-slate-400 font-bold">No bank transactions found for selected filter</td></tr>`;
        return;
      }

      tbody.innerHTML = entries.map(e => {
        const cr = parseFloat(e.credit_amount || 0);
        const dr = parseFloat(e.debit_amount || 0);
        const bal = parseFloat(e.balance_after || 0);
        const isRec = Boolean(e.is_reconciled);

        return `
          <tr class="${isRec ? 'bg-emerald-50/30' : 'hover:bg-purple-50/40'}">
            <td class="p-2.5 font-mono whitespace-nowrap font-bold">${e.txn_date || '-'}</td>
            <td class="p-2.5 font-bold text-brand-violet">${e.bank_label}</td>
            <td class="p-2.5">
              <span class="font-bold text-slate-800 block">${e.branch_name || 'Head Office'}</span>
              <span class="px-1.5 py-0.5 bg-purple-100 text-purple-900 rounded text-[10px] font-bold">${e.category}</span>
            </td>
            <td class="p-2.5">
              <b>${e.party_name || '-'}</b>
              <span class="block text-[11px] text-slate-500">${e.description || ''}</span>
            </td>
            <td class="p-2.5 font-mono font-bold text-indigo-900">${e.reference_no || '-'}</td>
            <td class="p-2.5 text-right font-mono font-black text-emerald-700">${cr > 0 ? '+ ₹' + cr.toLocaleString('en-IN', { minimumFractionDigits: 2 }) : '-'}</td>
            <td class="p-2.5 text-right font-mono font-black text-rose-600">${dr > 0 ? '- ₹' + dr.toLocaleString('en-IN', { minimumFractionDigits: 2 }) : '-'}</td>
            <td class="p-2.5 text-right font-mono font-black text-slate-900 bg-amber-50/50">₹ ${bal.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</td>
            <td class="p-2.5 text-center">
              <button type="button" onclick="toggleBankLedgerReconcile(${e.id})" class="px-2.5 py-1 rounded-lg text-[11px] font-black cursor-pointer ${isRec ? 'bg-emerald-600 text-white' : 'bg-amber-100 text-amber-950 border border-amber-400'}">
                ${isRec ? '✓ Verified' : '⏳ Verify'}
              </button>
            </td>
          </tr>
        `;
      }).join('');
    } catch (err) {
      if (tbody) tbody.innerHTML = `<tr><td colspan="9" class="p-4 text-center text-rose-600 font-bold">❌ ${err.message}</td></tr>`;
    }
  }

  async function submitManualBankLedgerEntry() {
    const bankId = document.getElementById('cbp_entry_bank')?.value;
    const rawType = document.getElementById('cbp_entry_type')?.value;
    const amt = parseFloat(document.getElementById('cbp_entry_amt')?.value) || 0;
    const ref = document.getElementById('cbp_entry_ref')?.value.trim() || '-';
    const desc = document.getElementById('cbp_entry_desc')?.value.trim() || '';

    if (!bankId || amt <= 0) return alert("Please select a bank account and enter a valid amount.");

    const isOpening = (rawType === 'OPENING');
    const entryType = isOpening ? 'CREDIT' : rawType;

    const res = await fetch('/api/hq/bank-ledger/manual-entry', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        company_bank_id: parseInt(bankId),
        entry_type: entryType,
        is_opening: isOpening,
        amount: amt,
        reference_no: ref,
        description: desc || (isOpening ? 'Opening Bank Balance' : 'Direct Bank Entry'),
        admin_id: currentUser?.id || 1
      })
    });
    const out = await res.json();
    if (res.ok) {
      alert("✅ " + out.message);
      document.getElementById('cbp_entry_amt').value = '';
      document.getElementById('cbp_entry_ref').value = '';
      document.getElementById('cbp_entry_desc').value = '';
      loadCompanyBankPassbookData();
    } else {
      alert("❌ " + (out.detail || "Failed to save entry"));
    }
  }

  async function toggleBankLedgerReconcile(entryId) {
    const res = await fetch(`/api/hq/bank-ledger/${entryId}/toggle-reconcile`, { method: 'POST' });
    if (res.ok) {
      loadCompanyBankPassbookData();
    }
  }

// ===== Extracted from index.html (Lines 13585 - 13769) =====
  let adminBankLockersCache = [];

  async function loadAdminBankLockers() {
    try {
      if (!Array.isArray(companyBanksCache) || companyBanksCache.length === 0) {
        const bkRes = await fetch('/api/admin/company-banks?t=' + Date.now());
        const bkData = await bkRes.json();
        companyBanksCache = bkData.data || [];
      }

      const bankSel = document.getElementById('adm_locker_bank_id');
      if (bankSel) {
        const prevVal = bankSel.value;
        bankSel.innerHTML = `<option value="">-- நிறுவன வங்கியைத் தேர்வு செய்க --</option>` +
          (companyBanksCache || []).map(b => `<option value="${b.id}">${b.bank_name} - ${b.account_no} (${b.branch_name || ''})</option>`).join('');
        if (prevVal && companyBanksCache.some(b => String(b.id) === prevVal)) bankSel.value = prevVal;
      }

      const res = await fetch('/api/admin/bank-lockers?include_inactive=true&t=' + Date.now());
      const out = await res.json();
      adminBankLockersCache = out.data || [];

      const tbody = document.getElementById('adminBankLockersTbody');
      if (tbody) {
        tbody.innerHTML = adminBankLockersCache.length === 0
          ? `<tr><td colspan="5" class="p-4 text-center text-slate-400">லாக்கர்கள் எதுவும் சேர்க்கப்படவில்லை</td></tr>`
          : adminBankLockersCache.map(l => {
              const isAct = l.is_active !== false;
              return `
                <tr class="${isAct ? '' : 'bg-slate-50 opacity-75'}">
                  <td class="p-2.5 font-bold text-brand-violet">${l.bank_label}</td>
                  <td class="p-2.5 font-black text-amber-950">${l.locker_name}</td>
                  <td class="p-2.5 font-mono">${l.locker_no || '-'}</td>
                  <td class="p-2.5">
                    <span class="px-2 py-0.5 rounded font-black text-[10px] ${isAct ? 'bg-emerald-100 text-emerald-900' : 'bg-rose-100 text-rose-800'}">
                      ${isAct ? '● Active' : '○ Deactive'}
                    </span>
                  </td>
                  <td class="p-2.5 text-center space-x-1 whitespace-nowrap">
                    <button type="button" onclick="toggleAdminBankLockerStatus(${l.id})" class="px-2 py-0.5 ${isAct ? 'bg-emerald-100 hover:bg-emerald-200 text-emerald-900 border-emerald-300' : 'bg-slate-200 hover:bg-slate-300 text-slate-800 border-slate-400'} border rounded font-bold text-[11px] cursor-pointer">
                      ${isAct ? '✅ Active' : '⛔ Deactive'}
                    </button>
                    <button type="button" onclick="editAdminBankLocker(${l.id})" class="px-2 py-0.5 bg-amber-100 hover:bg-amber-200 text-amber-900 border border-amber-300 rounded font-bold text-[11px] cursor-pointer">✏️ எடிட்</button>
                    <button type="button" onclick="deleteAdminBankLocker(${l.id})" class="px-2 py-0.5 bg-rose-100 hover:bg-rose-200 text-rose-800 rounded font-bold text-[11px] cursor-pointer">டிலீட்</button>
                  </td>
                </tr>
              `;
            }).join('');
      }
    } catch (e) {}
  }

  function editAdminBankLocker(id) {
    const item = adminBankLockersCache.find(x => x.id === id);
    if (!item) return;
    document.getElementById('edit_locker_id').value = item.id;
    document.getElementById('adm_locker_bank_id').value = item.company_bank_id;
    document.getElementById('adm_locker_name').value = item.locker_name || '';
    document.getElementById('adm_locker_no').value = item.locker_no || '';
    document.getElementById('admLockerFormTitle').innerText = `✏️ லாக்கர் திருத்தம்: ${item.locker_name}`;
    document.getElementById('btnSubmitLocker').innerText = "💾 மாற்றங்களைச் சேமி";
    document.getElementById('btnCancelLockerEdit').classList.remove('hidden');
    document.getElementById('adm_locker_name').focus();
  }

  function resetAdminBankLockerForm() {
    document.getElementById('edit_locker_id').value = '';
    document.getElementById('adm_locker_name').value = '';
    document.getElementById('adm_locker_no').value = '';
    document.getElementById('admLockerFormTitle').innerText = "🔐 வங்கி வாரியான லாக்கர்கள் உருவாக்கம் (Bank Lockers Master)";
    document.getElementById('btnSubmitLocker').innerText = "+ லாக்கரைச் சேர்";
    document.getElementById('btnCancelLockerEdit').classList.add('hidden');
  }

  async function submitAdminBankLocker() {
    const editId = document.getElementById('edit_locker_id')?.value;
    const bankId = document.getElementById('adm_locker_bank_id')?.value;
    const lockerName = document.getElementById('adm_locker_name')?.value.trim();
    const lockerNo = document.getElementById('adm_locker_no')?.value.trim();
    if (!bankId || !lockerName) return alert("நிறுவன வங்கி மற்றும் லாக்கர் பெயரை உள்ளிடவும்.");

    const url = editId ? `/api/admin/bank-locker/${editId}` : '/api/admin/bank-locker/create';
    const method = editId ? 'PUT' : 'POST';

    const res = await fetch(url, {
      method: method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ company_bank_id: parseInt(bankId), locker_name: lockerName, locker_no: lockerNo })
    });
    const out = await res.json();
    if (res.ok) {
      alert("✅ " + out.message);
      resetAdminBankLockerForm();
      loadAdminBankLockers();
    } else alert("❌ " + (out.detail || "பிழை"));
  }

  async function toggleAdminBankLockerStatus(id) {
    const res = await fetch(`/api/admin/bank-locker/${id}/toggle-active`, { method: 'PATCH' });
    const out = await res.json();
    if (res.ok) {
      alert("✅ " + out.message);
      loadAdminBankLockers();
    } else alert("❌ " + (out.detail || "மாற்ற முடியவில்லை"));
  }

  async function deleteAdminBankLocker(id) {
    if (!confirm("இந்த லாக்கரை நிரந்தரமாக நீக்கவா?")) return;
    const res = await fetch(`/api/admin/bank-locker/${id}`, { method: 'DELETE' });
    const out = await res.json();
    if (res.ok) {
      alert("✅ " + out.message);
      loadAdminBankLockers();
    } else alert("❌ " + (out.detail || "நீக்க முடியவில்லை"));
  }

  function filterLockersForSelectedBank() {
    const bankId = document.getElementById('bp_company_bank_id')?.value;
    const lockerSel = document.getElementById('bp_locker_name');
    if (!lockerSel) return;

    const matched = adminBankLockersCache.filter(l => String(l.company_bank_id) === String(bankId) && l.is_active !== false);
    if (matched.length === 0) {
      lockerSel.innerHTML = `<option value="">-- இந்த வங்கிக்கு Active லாக்கர் இல்லை --</option>`;
    } else {
      lockerSel.innerHTML = `<option value="">-- லாக்கர் பெயரைத் தேர்வு செய்க --</option>` +
        matched.map(l => `<option value="${l.locker_name}">${l.locker_name}${l.locker_no ? ' (' + l.locker_no + ')' : ''}</option>`).join('');
    }
  }

  document.getElementById('bp_company_bank_id')?.addEventListener('change', filterLockersForSelectedBank);

  const _origLoadCompanyBanksList = loadCompanyBanksList;
  loadCompanyBanksList = async function() {
    await _origLoadCompanyBanksList();
    await loadAdminBankLockers();
  };

  const _origOpenHqBankPledgeModal = openHqBankPledgeModal;
  openHqBankPledgeModal = async function() {
    await _origOpenHqBankPledgeModal();
    await loadAdminBankLockers();
    filterLockersForSelectedBank();
  };

  submitHqBankPledgeForm = async function() {
    const lnos = getSelectedPacketLoanNos();
    const compBankId = document.getElementById('bp_company_bank_id').value;
    const lockerName = document.getElementById('bp_locker_name')?.value.trim();
    const bankRef = document.getElementById('bp_bank_loan_ref').value.trim();
    const amt = parseFloat(document.getElementById('bp_received_amt').value) || 0;
    const chg = parseFloat(document.getElementById('bp_charges_amt').value) || 0;
    const tokenInput = document.getElementById('bp_token_photo');

    if (!compBankId || !bankRef || amt <= 0) return alert("நிறுவன வங்கி, கடன் எண் மற்றும் பெற்ற தொகையை உள்ளிடவும்.");
    if (!lockerName) return alert("🔐 தயவுசெய்து லாக்கர் பெயரைக் (Locker Name) கட்டாயம் தேர்வு செய்யவும்!");
    if (!tokenInput || !tokenInput.files || !tokenInput.files[0]) return alert("📸 வங்கி அளித்த டோக்கன் படத்தைக் கட்டாயம் இணைக்கவும்!");

    const btn = document.getElementById('btnSubmitBankPledge');
    if (btn) { btn.disabled = true; btn.innerText = "அனுப்பப்படுகிறது..."; }

    try {
      const tokenBase64 = await readFileAsBase64(tokenInput);
      const res = await fetch('/api/hq/packets/bank-pledge', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          loan_nos: lnos, company_bank_id: parseInt(compBankId), bank_locker_name: lockerName,
          bank_loan_ref: bankRef, total_received_amount: amt, bank_charges: chg,
          token_photo: tokenBase64, staff_id: currentUser?.id || 1
        })
      });
      const out = await res.json();
      if (res.ok) {
        alert("✅ " + out.message);
        closeHqBankPledgeModal();
        loadGoldPacketsList();
      } else alert("❌ " + (out.detail || "பிழை"));
    } catch (e) {
      alert("❌ இணைப்புப் பிழை: " + e.message);
    } finally {
      if (btn) { btn.disabled = false; btn.innerText = "✓ 2-வது HQ சரிபார்ப்புக்கு அனுப்பு"; }
    }
  };

// ===== Extracted from index.html (Lines 13770 - 13930) =====
  (function fixCustomerNameInAllTablesClean() {
    if (window._fixCustomerNameInAllTablesCleanDone) return;
    window._fixCustomerNameInAllTablesCleanDone = true;

    const nameByLoan = {};
    const nameByVisit = {};
    const nameByCustId = {};
    const fetchedLoans = new Set();
    const fetchedVisits = new Set();

    function pickValidName(obj) {
      if (!obj || typeof obj !== 'object') return '';
      const raw =
        obj.customer_name ||
        obj.cust_name ||
        obj.full_name ||
        obj.name ||
        obj.beneficiary_name ||
        obj.mg_customers?.name ||
        obj.mg_customers?.full_name ||
        obj.mg_customers?.name ||
        obj.customer?.name ||
        '';
      const val = String(raw).trim();
      if (!val || val === '-' || val.startsWith('வாடிக்கையாளர் #')) return '';
      return val;
    }

    function storeFromRows(rows, urlStr = '') {
      if (!Array.isArray(rows)) return;
      rows.forEach(r => {
        const nm = pickValidName(r);
        if (!nm) return;

        if (r.loan_no) {
          nameByLoan[String(r.loan_no).trim().toUpperCase()] = nm;
        }
        if (r.customer_id) {
          nameByCustId[String(r.customer_id).trim()] = nm;
        }
        if (urlStr.includes('customer') && r.id) {
          nameByCustId[String(r.id).trim()] = nm;
        }
        if (r.id && (urlStr.includes('visit') || urlStr.includes('exemption') || urlStr.includes('approval'))) {
          nameByVisit[String(r.id).trim()] = nm;
        }
      });
    }

    const origFetch = window.fetch;
    window.fetch = async function() {
      const resp = await origFetch.apply(this, arguments);
      try {
        const clone = resp.clone();
        const urlStr = typeof arguments[0] === 'string' ? arguments[0] : (arguments[0]?.url || '');
        const json = await clone.json().catch(() => null);
        if (json) {
          if (Array.isArray(json)) storeFromRows(json, urlStr);
          if (Array.isArray(json.data)) storeFromRows(json.data, urlStr);
          ['pending_kyc', 'pending_updates', 'pending_visits', 'pending_payouts', 'pending_receipts'].forEach(k => {
            if (Array.isArray(json[k])) storeFromRows(json[k], urlStr);
          });
          if (json.visit && json.customer) {
            const cNm = pickValidName(json.customer);
            if (cNm) {
              if (json.visit.id) nameByVisit[String(json.visit.id)] = cNm;
              if (json.visit.customer_id) nameByCustId[String(json.visit.customer_id)] = cNm;
            }
          }
        }
      } catch (e) {}
      return resp;
    };

    async function fetchLoanName(lno) {
      if (fetchedLoans.has(lno) || nameByLoan[lno]) return;
      fetchedLoans.add(lno);
      try {
        const r = await origFetch(`/api/hq/master-audit-search?query=${encodeURIComponent(lno)}`);
        if (r && r.ok) {
          const d = await r.json().catch(() => null);
          const nm = pickValidName(d?.customer) || pickValidName(d);
          if (nm) nameByLoan[lno] = nm;
        }
      } catch (e) {}
    }

    async function fetchVisitName(vid) {
      if (fetchedVisits.has(vid) || nameByVisit[vid]) return;
      fetchedVisits.add(vid);
      try {
        const r = await origFetch(`/api/hq/visit-details/${encodeURIComponent(vid)}`);
        if (r && r.ok) {
          const d = await r.json().catch(() => null);
          const nm = pickValidName(d?.customer) || pickValidName(d?.visit);
          if (nm) nameByVisit[vid] = nm;
        }
      } catch (e) {}
    }

    function updateNameColumns() {
      document.querySelectorAll('table').forEach(tbl => {
        const ths = Array.from(tbl.querySelectorAll('th')).map(th => th.innerText.trim().toLowerCase());
        const colIdx = ths.findIndex(t =>
          t.includes('வாடிக்கையாளர்') ||
          t.includes('customer') ||
          t === 'பெயர்' ||
          t === 'name'
        );
        if (colIdx === -1) return;

        tbl.querySelectorAll('tbody tr').forEach(tr => {
          const tds = tr.querySelectorAll('td');
          const cell = tds[colIdx];
          if (!cell) return;

          const curTxt = cell.innerText.trim();
          if (curTxt !== '-' && curTxt !== '' && !curTxt.startsWith('வாடிக்கையாளர் #')) return;

          const rowTxt = tr.innerText || '';

          // 1. கடன் எண் மூலம் பெயர் எடுத்தல் (எ.கா: KMK/1401, AVL/0050)
          const loanMatch = rowTxt.match(/\b[A-Z]{2,6}\/\d+\b/i);
          if (loanMatch) {
            const lno = loanMatch[0].toUpperCase();
            if (nameByLoan[lno]) {
              cell.innerText = nameByLoan[lno];
            } else {
              fetchLoanName(lno);
            }
            return;
          }

          // 2. வருகை எண் மூலம் பெயர் எடுத்தல் (எ.கா: #VIS-4)
          const visMatch = rowTxt.match(/#VIS-(\d+)/i);
          if (visMatch) {
            const vid = visMatch[1];
            if (nameByVisit[vid]) {
              cell.innerText = nameByVisit[vid];
            } else {
              fetchVisitName(vid);
            }
            return;
          }

          // 3. வாடிக்கையாளர் ID மூலம் பெயர் எடுத்தல்
          if (tr.dataset?.customerId && nameByCustId[tr.dataset.customerId]) {
            cell.innerText = nameByCustId[tr.dataset.customerId];
          }
        });
      });
    }

    const mo = new MutationObserver(() => updateNameColumns());
    if (document.body) {
      mo.observe(document.body, { childList: true, subtree: true });
    }
    setInterval(updateNameColumns, 1500);
  })();

// ===== Extracted from index.html (Lines 13931 - 14127) =====
  (function enhanceVisitDetailModalFullView() {
    if (window._enhanceVisitDetailModalFullViewDone) return;
    window._enhanceVisitDetailModalFullViewDone = true;

    window.viewVisitDetails = async function(visitId) {
      const modal = document.getElementById('visitDetailModal');
      const container = document.getElementById('vd_loans_container');
      const denomBox = document.getElementById('vd_denom_box');

      document.getElementById('vd_title').innerText = `வருகை முழு விபரம் (#VIS-${visitId})`;
      container.innerHTML = `<p class="text-xs text-brand-violet font-bold text-center py-4">அனைத்து நடவடிக்கைகளும் திரட்டப்படுகின்றன...</p>`;
      denomBox.innerHTML = '';
      modal.classList.remove('hidden');
      modal.style.display = 'flex';

      try {
        const res = await fetch(`/api/hq/visit-details/${visitId}?t=${Date.now()}`);
        const data = await res.json();
        if (!res.ok) {
          container.innerHTML = `<p class="text-xs text-rose-600 text-center py-4">❌ பிழை: ${data.detail}</p>`;
          return;
        }

        const v = data.visit || {};
        const c = data.customer || {};
        const b = data.branch || {};
        const s = data.settlement || {};
        const otp = data.otp_info || {};

        // 1. அடிப்படை விபரம்
        document.getElementById('vd_cust_name').innerText = c.name || '-';
        document.getElementById('vd_cust_mobile').innerText = c.mobile || '-';
        document.getElementById('vd_branch').innerText = `${b.branch_name || 'கிளை'} (${b.branch_code || v.branch_id})`;
        document.getElementById('vd_purpose').innerText = v.actions_summary || v.purpose || '-';
        document.getElementById('vd_net_amount').innerText = `₹ ${parseFloat(v.net_amount || s.net_amount || 0).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
        document.getElementById('vd_settle_type').innerText = s.settlement_type || 'நேரடித் தீர்வு';

        // 2. ரொக்கம், வங்கி & தாள்கள் விபரம்
        const cashAmt = parseFloat(v.cash_amount || s.cash_amount || 0);
        const bankAmt = parseFloat(v.bank_amount || s.bank_amount || 0);
        document.getElementById('vd_cash_amt').innerText = `₹ ${cashAmt.toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
        document.getElementById('vd_bank_amt').innerText = `₹ ${bankAmt.toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
        document.getElementById('vd_bank_ref').innerText = s.bank_ref_no ? `Ref: ${s.bank_ref_no} (${s.bank_name || ''})` : '';

        const denomArr = s.mg_cash_denominations || s.test_cash_denominations || [];
        const dObj = denomArr.length > 0 ? denomArr[0] : null;
        if (dObj) {
          denomBox.innerHTML = `
            <span><b>500:</b> ${dObj.c_500 || 0}</span> |
            <span><b>200:</b> ${dObj.c_200 || 0}</span> |
            <span><b>100:</b> ${dObj.c_100 || 0}</span> |
            <span><b>50:</b> ${dObj.c_50 || 0}</span> |
            <span><b>20:</b> ${dObj.c_20 || 0}</span> |
            <span><b>10:</b> ${dObj.c_10 || 0}</span> |
            <span><b>சில்லறை:</b> ₹${dObj.c_coins || 0}</span>
          `;
        } else {
          denomBox.innerHTML = `<span class="text-slate-400">ரொக்கத் தாள்கள் பதிவு செய்யப்படவில்லை.</span>`;
        }

        // 3. OTP நிலை
        const otpBadge = document.getElementById('vd_otp_badge');
        const otpText = document.getElementById('vd_otp_text');
        if (v.otp_exempted === true || v.otp_exemption_status === 'APPROVED') {
          otpBadge.innerText = "விலக்கு அளிக்கப்பட்டது (EXEMPTED)";
          otpBadge.className = "px-2.5 py-1 rounded-lg font-black text-[11px] bg-emerald-100 text-emerald-800 border border-emerald-300";
          otpText.innerText = "தலைமையகத்தின் சிறப்பு அனுமதியுடன் OTP விலக்கு பெற்று பரிவர்த்தனை செய்யப்படுகிறது.";
        } else if (otp.otp_code) {
          otpBadge.innerText = otp.is_verified ? "சரிபார்க்கப்பட்டது (VERIFIED)" : "நிலுவையில் (PENDING)";
          otpBadge.className = otp.is_verified ? "px-2.5 py-1 rounded-lg font-black text-[11px] bg-emerald-100 text-emerald-800 border border-emerald-300" : "px-2.5 py-1 rounded-lg font-black text-[11px] bg-amber-100 text-amber-900 border border-yellow-300";
          otpText.innerText = `அனுப்பப்பட்ட OTP: [${otp.otp_code}] | மொபைல்: ${otp.mobile}`;
        } else {
          otpBadge.innerText = "இல்லை";
          otpBadge.className = "px-2.5 py-1 rounded-lg font-black text-[11px] bg-slate-100 text-slate-600";
          otpText.innerText = "இந்த வருகைக்கு OTP கோரிக்கை எதுவும் இன்னும் உருவாக்கப்படவில்லை.";
        }

        // 4. இந்த வருகையில் நடந்த அனைத்து நடவடிக்கைகளையும் வரிசையாகக் காட்டுதல்
        let htmlBlocks = [];

        if (v.actions_summary) {
          htmlBlocks.push(`
            <div class="p-2.5 bg-indigo-50 rounded-xl border border-indigo-200 text-xs">
              <span class="font-black text-indigo-950 block">📋 வருகை நடவடிக்கைச் சுருக்கம்:</span>
              <span class="text-slate-800 font-semibold">${v.actions_summary}</span>
            </div>
          `);
        }

        // A. புதிய நகைக்கடன்கள் + நகைப் படம் + நகைகள் பட்டியல்
        (data.loans || []).forEach(loan => {
          const itemsList = loan.mg_gold_loan_items || loan.test_gold_loan_items || [];
          const itemsHtml = itemsList.map(it =>
            `<span class="inline-block bg-white border border-purple-200 px-2 py-0.5 rounded text-[11px] mr-1 mb-1">
              ${it.item_type} (${it.item_count} எண்) - Gross: <b>${it.gross_weight}g</b> | Net: <b class="text-emerald-700">${it.net_weight}g</b> (${it.purity})
            </span>`
          ).join('');
        
          const photoSrc = loan.ornament_photo || loan.photo_url || '';
          const photoHtml = photoSrc ? `
            <div class="mt-2 flex items-center gap-3 bg-white p-2 rounded-xl border border-amber-300">
              <img src="${photoSrc}" onclick="previewDocImage('${photoSrc}')" class="w-20 h-20 rounded-xl object-cover border-2 border-brand-gold cursor-pointer shrink-0" title="பெரிதாகப் பார்க்க கிளிக் செய்யவும்">
              <div class="space-y-1">
                <span class="text-[11px] font-black text-amber-950 block">📸 அடகு நகையின் புகைப்படம்</span>
                <button type="button" onclick="previewDocImage('${photoSrc}')" style="background-color:#d97706;color:#fff;" class="px-3 py-1 rounded-lg text-[11px] font-bold shadow cursor-pointer">🔍 படத்தைப் பெரிதாக்கிப் பார்</button>
              </div>
            </div>
          ` : `<div class="mt-1 text-[11px] text-rose-600 font-bold">⚠️ நகையின் புகைப்படம் இணைக்கப்படவில்லை</div>`;
        
          const procFeeVal = parseFloat(loan.charges_amount || 0);
        
          htmlBlocks.push(`
            <div class="p-3 bg-purple-50/70 rounded-xl border-2 border-purple-200 text-xs space-y-1.5">
              <div class="flex justify-between items-center font-bold">
                <span class="text-brand-violet font-mono text-sm">🪙 புதிய நகைக்கடன்: ${loan.loan_no}</span>
                <span class="text-rose-600 font-black text-sm">கடன் தொகை: ₹${parseFloat(loan.loan_amount || 0).toLocaleString('en-IN')}</span>
              </div>
              <div class="text-[11px] text-slate-600">திட்டம்: <b>${loan.scheme_name}</b> | Processing கட்டணம்: <b>₹${procFeeVal.toLocaleString('en-IN')}</b> | நிகர எடை: <b>${loan.total_net_weight || 0}g</b></div>
              <div class="pt-1">${itemsHtml || '<span class="text-slate-400">நகைகள் விபரம் இல்லை</span>'}</div>
              ${photoHtml}
            </div>
          `);
        });

        // B. வட்டி வரவு / பகுதி அசல் / கடன் முடிப்பு (Duplicate வராமல் ஒரே முறை மட்டும் காட்டல்)
        const seenRepayments = new Set();
        (data.repayments || []).forEach(rp => {
          const actLabels = { 'INTEREST': 'வட்டி வரவு', 'PART_PRINCIPAL': 'பகுதி அசல் + வட்டி', 'FULL_CLOSURE': 'முழு கடன் முடிப்பு' };
          const totalRepAmt =
            (parseFloat(rp.interest_paid || 0) - parseFloat(rp.discount_amount || 0)) +
            parseFloat(rp.principal_paid || 0) +
            parseFloat(rp.other_charges || 0) +
            parseFloat(rp.auction_notice_charges || 0);

          const dupKey = `${rp.action_type || ''}__${rp.loan_no || rp.loan_id || ''}__${totalRepAmt}`;
          if (seenRepayments.has(dupKey)) return;
          seenRepayments.add(dupKey);

          htmlBlocks.push(`
            <div class="p-3 bg-emerald-50/70 rounded-xl border border-emerald-300 text-xs space-y-1">
              <div class="flex justify-between font-bold">
                <span class="text-emerald-900">💵 ${actLabels[rp.action_type] || rp.action_type} (${rp.loan_no})</span>
                <span class="text-emerald-700 font-black">மொத்த வரவு: ₹${totalRepAmt.toLocaleString('en-IN')}</span>
              </div>
              <div class="text-[11px] text-slate-700">வட்டி: <b>₹${rp.interest_paid || 0}</b> | தள்ளுபடி: <b>₹${rp.discount_amount || 0}</b> | அசல்: <b>₹${rp.principal_paid || 0}</b> | இதர கட்டணம்: <b>₹${(parseFloat(rp.other_charges||0) + parseFloat(rp.auction_notice_charges||0))}</b></div>
            </div>
          `);
        });

        // C. பழைய தங்கம் வாங்குதல் (GP)
        (data.gold_purchases || []).forEach(gp => {
          htmlBlocks.push(`
            <div class="p-3 bg-amber-50 rounded-xl border border-amber-300 text-xs flex justify-between items-center">
              <div>
                <b class="text-amber-950">🛍️ நகை வாங்குதல் (${gp.gp_no})</b>
                <span class="block text-[11px] text-slate-600">${gp.total_items} நகைகள் | நிகர எடை: ${gp.total_net_weight}g</span>
              </div>
              <b class="text-rose-600 font-black">₹${parseFloat(gp.total_purchase_amount || 0).toLocaleString('en-IN')}</b>
            </div>
          `);
        });

        // D. நகை விற்பனை (GS)
        (data.gold_sales || []).forEach(gs => {
          htmlBlocks.push(`
            <div class="p-3 bg-indigo-50 rounded-xl border border-indigo-200 text-xs flex justify-between items-center">
              <div>
                <b class="text-indigo-950">💍 நகை விற்பனை (${gs.gs_no})</b>
                <span class="block text-[11px] text-slate-600">Tag: ${gs.item_tag_no} | நிகர எடை: ${gs.net_weight}g</span>
              </div>
              <b class="text-emerald-700 font-black">₹${parseFloat(gs.total_sale_amount || 0).toLocaleString('en-IN')}</b>
            </div>
          `);
        });

        // E. GSS / RD / SI பரிவர்த்தனைகள்
        (data.gss_txns || []).forEach(g => {
          htmlBlocks.push(`<div class="p-2.5 bg-purple-50 rounded-xl border border-purple-200 text-xs flex justify-between"><b>✨ நகை சேமிப்பு (GSS - ${g.receipt_no})</b><b class="text-emerald-700">₹${parseFloat(g.amount_paid||0).toLocaleString('en-IN')} (${g.weight_credited||0}g)</b></div>`);
        });
        (data.rd_txns || []).forEach(r => {
          htmlBlocks.push(`<div class="p-2.5 bg-blue-50 rounded-xl border border-blue-200 text-xs flex justify-between"><b>💰 தொடர்வைப்பு (RD - ${r.receipt_no})</b><b class="text-emerald-700">₹${parseFloat(r.amount_paid||0).toLocaleString('en-IN')}</b></div>`);
        });
        (data.si_payouts || []).forEach(sp => {
          htmlBlocks.push(`<div class="p-2.5 bg-teal-50 rounded-xl border border-teal-200 text-xs flex justify-between"><b>💎 SI வட்டி பட்டுவாடா (${sp.voucher_no})</b><b class="text-rose-600">₹${parseFloat(sp.return_amount||0).toLocaleString('en-IN')}</b></div>`);
        });

        container.innerHTML = htmlBlocks.length > 0
          ? htmlBlocks.join('')
          : `<p class="text-xs text-slate-400 text-center py-3">இந்த வருகைக்குரிய விரிவான பதிவுகள் கிடைக்கவில்லை.</p>`;

      } catch (err) {
        container.innerHTML = `<p class="text-xs text-rose-600 text-center py-4">❌ இணைப்புப் பிழை: ${err.message}</p>`;
      }
    };
  })();

// ===== Extracted from index.html (Lines 14128 - 14174) =====
  (function lockLoanNumberOnWaiverApproval() {
    if (window._lockLoanNumberOnWaiverApprovalDone) return;
    window._lockLoanNumberOnWaiverApprovalDone = true;

    const origFetchAutoLoanNo = window.fetchAutoLoanNumber;
    if (typeof origFetchAutoLoanNo === 'function') {
      window.fetchAutoLoanNumber = async function() {
        // Waiver ஒப்புதல் பெற்று செயலில் உள்ள கடனுக்கு கடன் எண் மாறாமல் தடுத்தல்
        if (typeof activeLoanWaiverState !== 'undefined' && activeLoanWaiverState && activeLoanWaiverState.status === 'APPROVED' && !activeLoanWaiverState.used) {
          const loanNoEl = document.getElementById('loan_no');
          if (loanNoEl && activeLoanWaiverState.locked_loan_no) {
            loanNoEl.value = activeLoanWaiverState.locked_loan_no;
          }
          return;
        }
        return origFetchAutoLoanNo.apply(this, arguments);
      };
    }

    const origRestore = window.restoreCustomerDraft;
    if (typeof origRestore === 'function') {
      window.restoreCustomerDraft = function(customerId) {
        let drafts = [];
        try {
          drafts = JSON.parse(localStorage.getItem('counter_held_drafts') || '[]');
        } catch (e) {}
        const target = drafts.find(d => String(d.customer?.id) === String(customerId));
        const lockedNo = String(target?.approved_deviation?.loan_no || target?.reserved_loan_no || '').trim();

        const res = origRestore.apply(this, arguments);

        if (lockedNo) {
          const loanNoEl = document.getElementById('loan_no');
          if (loanNoEl) {
            loanNoEl.value = lockedNo;
            loanNoEl.readOnly = true;
          }
          if (typeof activeLoanWaiverState !== 'undefined' && activeLoanWaiverState) {
            activeLoanWaiverState.locked_loan_no = lockedNo;
          }
        }
        return res;
      };
    }
  })();

// ===== Extracted from index.html (Lines 14175 - 14659) =====
  (function initHqAdminToolsAndPrintService() {
    if (window._hqAdminToolsAndPrintServiceDone) return;
    window._hqAdminToolsAndPrintServiceDone = true;

    function isHqOrAdminUser() {
      // உள்நுழைந்த பயனரின் நேரடி உரிமைகளை (currentUser.permissions) சரிபார்த்தல்
      const u = window.currentUser || JSON.parse(localStorage.getItem('gold_app_user') || 'null');
      if (!u) return false;
      const p = u.permissions || {};
      const role = String(u.role_key || '').toUpperCase();
      return (
        role === 'HQ_ADMIN' ||
        role === 'ADMIN' ||
        p.can_manage_users === true ||
        p.can_approve_kyc === true ||
        p.can_audit_documents === true
      );
    }

    // 1. Master Audit & Sync (Admin / HQ மட்டும்)
    window.runSingleMasterAudit = async function() {
      if (!isHqOrAdminUser()) {
        return alert("❌ அனுமதி மறுக்கப்பட்டது: அட்மின் / தலைமையகப் பயனர்கள் மட்டுமே இதைப் பயன்படுத்த முடியும்!");
      }

      try {
        const res = await fetch('/api/audit/master-check-and-sync', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ auto_sync: false, role: 'ADMIN' })
        });
        const out = await res.json();
        if (!res.ok) return alert("❌ " + (out.detail || "Audit தோல்வியடைந்தது"));

        const lines = (out.discrepancies || []).slice(0, 15).map(d => "• " + d.message);
        const extra = (out.discrepancies || []).length > 15
          ? `\n... மற்றும் ${out.discrepancies.length - 15} விவரங்கள் உள்ளன.`
          : "";

        const wantSync = confirm(
          "📋 Master Audit அறிக்கை:\n" +
          "• சோதிக்கப்பட்ட வருகைகள்: " + (out.total_visits_checked ?? 0) + "\n" +
          "• கண்டறியப்பட்ட முரண்பாடுகள்: " + (out.discrepancy_count ?? 0) + "\n" +
          (lines.length ? "\nவிவரங்கள்:\n" + lines.join("\n") + extra : "\nஎந்த விடுபடலும் இல்லை!") +
          "\n\nஇப்போது விடுபட்ட பாக்கெட்டுகளை Auto-Sync செய்ய வேண்டுமா?"
        );
        if (!wantSync) return;

        const syncRes = await fetch('/api/audit/master-check-and-sync', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ auto_sync: true, role: 'ADMIN' })
        });
        const syncOut = await syncRes.json();
        if (!syncRes.ok) return alert("❌ " + (syncOut.detail || "Sync தோல்வியடைந்தது"));

        alert(
          "✅ Sync முடிந்தது!\n" +
          "புதிதாகச் சேர்க்கப்பட்ட பாக்கெட்டுகள்: " + (syncOut.synced_packets_count ?? 0)
        );
      } catch (err) {
        alert("❌ இணைப்புப் பிழை: " + err.message);
      }
    };

    // 2. HQ Print Service — RD Certificate
    let allPrintRecords = [];
    let activeSubTab = 'PENDING';

    window.printHqRdCertificate = async function(rdAccountId, currentCount = 0) {
      try {
        const u = window.currentUser || JSON.parse(localStorage.getItem('gold_app_user') || '{}');
        const userName = u.full_name || 'HQ Admin';

        let dupReason = "";
        if (currentCount >= 1) {
          const reasonInput = prompt(
            `⚠️ இந்த RD சான்றிதழ் ஏற்கனவே ${currentCount} முறை அச்சிடப்பட்டுள்ளது.\nஇப்போது 'DUPLICATE / நகல்' முத்திரையுடன் மட்டுமே அச்சிடப்படும்.\n\nநகல் எடுப்பதற்கான காரணத்தை உள்ளிடவும்:`
          );
          if (reasonInput === null) return;
          dupReason = reasonInput.trim();
          if (!dupReason) {
            return alert("❌ நகல் எடுப்பதற்கான காரணத்தைக் கட்டாயம் உள்ளிட வேண்டும்!");
          }
        } else {
          const ok = confirm("இந்த RD சான்றிதழை அசலாக (ORIGINAL) அச்சிட உறுதி செய்கிறீர்களா?\n(இதன் பின் எடுக்கும் அனைத்துப் பிரதிகளும் DUPLICATE / நகல் என அச்சிடப்படும்)");
          if (!ok) return;
        }

        const res = await fetch(`/api/hq/rd-certificate/${rdAccountId}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            role: 'HQ',
            issued_by: userName,
            duplicate_reason: dupReason
          })
        });
        const out = await res.json();
        if (!res.ok) {
          return alert(out.detail || "❌ RD Certificate உருவாக்க முடியவில்லை");
        }

        if (typeof window.loadHqPrintServiceData === 'function') {
          window.loadHqPrintServiceData();
        }

        const acc = out.account || {};
        const cust = out.customer || {};
        const br = out.branch || {};
        const sch = out.scheme || {};

        const instAmt = Number(acc.installment_amount || acc.monthly_amount || sch.monthly_amount || 0);
        const tenure = Number(sch.tenure_months || sch.tenure_count || 12);
        const intRate = Number(sch.interest_rate || 0);
        const graceDays = Number(sch.grace_period_days || 5);
        const penaltyPer1k = Number(sch.penalty_per_thousand || 2);
        const lockMonths = Number(sch.locking_period_count || 12);

        const totalPrincipal = instAmt * tenure;
        const estInterest = Number(acc.proposed_benefit_amount || ((totalPrincipal * intRate * (tenure + 1)) / 2400));
        const maturityVal = Number(acc.maturity_amount || (totalPrincipal + estInterest));
        const startDateStr = String(acc.start_date || (acc.created_at || '').slice(0, 10) || '').slice(0, 10);
        let computedMaturityDate = acc.maturity_date || '-';
        if ((!acc.maturity_date || acc.maturity_date === '-') && /^\d{4}-\d{2}-\d{2}$/.test(startDateStr)) {
          const dt = new Date(startDateStr + 'T00:00:00Z');
          const freqUp = String(sch.frequency || 'MONTHLY').toUpperCase();
          if (freqUp === 'DAILY') {
            dt.setUTCDate(dt.getUTCDate() + tenure);
          } else if (freqUp === 'WEEKLY') {
            dt.setUTCDate(dt.getUTCDate() + (tenure * 7));
          } else {
            dt.setUTCMonth(dt.getUTCMonth() + tenure);
          }
          computedMaturityDate = dt.toISOString().slice(0, 10);
        }
        const nomName = acc.nominee_name || cust.nominee_name || '-';
        const nomRel = acc.nominee_relation || cust.nominee_relation || '';
        const nomineeDisplay = nomName !== '-' ? `${nomName}${nomRel ? ' (' + nomRel + ')' : ''}` : '-';

        // RD திட்டத்தில் உள்ள preclose_slabs மற்றும் locking_period_count அடிப்படையில் தானாக உருவாக்குதல்
        const dynamicSlabs = Array.isArray(sch.preclose_slabs) && sch.preclose_slabs.length > 0
          ? sch.preclose_slabs
          : (Array.isArray(sch.premature_slabs) && sch.premature_slabs.length > 0 ? sch.premature_slabs : []);

        let slabRowsHtml = '';

        if (lockMonths > 0) {
          slabRowsHtml += `
            <tr>
              <td style="border:1px solid #cbd5e1; padding:3px 6px;">${lockMonths} மாதங்களுக்கு முன் (Lock-in)</td>
              <td style="border:1px solid #cbd5e1; padding:3px 6px; font-weight:700;">அனுமதி இல்லை</td>
            </tr>
          `;
        }

        if (dynamicSlabs.length > 0) {
          slabRowsHtml += dynamicSlabs.map(s => {
            const periodTxt = s.period || (s.from_month !== undefined ? `${s.from_month} முதல் ${s.to_month} மாதங்கள் வரை` : '-');
            const rateTxt = s.rate || (s.rate_percent !== undefined ? `${s.rate_percent}% p.a.` : '-');
            return `
              <tr>
                <td style="border:1px solid #cbd5e1; padding:3px 6px;">${periodTxt}</td>
                <td style="border:1px solid #cbd5e1; padding:3px 6px; font-weight:700;">${rateTxt}</td>
              </tr>
            `;
          }).join('');
        } else {
          slabRowsHtml += `
            <tr>
              <td style="border:1px solid #cbd5e1; padding:3px 6px;">முன்முடிப்பு விதி</td>
              <td style="border:1px solid #cbd5e1; padding:3px 6px; font-weight:700;">திட்ட விதிமுறைகளின்படி கணக்கிடப்படும்</td>
            </tr>
          `;
        }

        const dupWatermarkHtml = out.is_duplicate
          ? `<div style="position:fixed; top:48%; left:50%; transform:translate(-50%, -50%) rotate(-32deg); font-size:74px; font-weight:900; color:rgba(220, 38, 38, 0.18); border:6px solid rgba(220, 38, 38, 0.22); padding:10px 30px; border-radius:16px; pointer-events:none; z-index:999; white-space:nowrap; letter-spacing:4px;">DUPLICATE / நகல்</div>`
          : '';

        const copyBadgeHtml = out.is_duplicate
          ? `<span style="background:#fee2e2; color:#b91c1c; border:1.5px solid #dc2626; padding:3px 10px; border-radius:6px; font-size:11px; font-weight:900;">DUPLICATE / நகல் (Copy #${out.print_count})</span>`
          : `<span style="background:#f3e8ff; color:#581c87; border:1.5px solid #723a91; padding:3px 10px; border-radius:6px; font-size:11px; font-weight:900;">ORIGINAL CERTIFICATE</span>`;

        const logoUrl = `${window.location.origin}/static/logo.png`;
        const printWin = window.open('', '_blank', 'width=900,height=1100');
        printWin.document.write(`
          <!DOCTYPE html>
          <html lang="ta">
          <head>
            <meta charset="UTF-8" />
            <title>RD Certificate - ${acc.rd_no || ''}</title>
            <style>
              @page { size: A4 portrait; margin: 10mm; }
              body { font-family: 'Segoe UI', Arial, sans-serif; margin: 0; padding: 0; color: #1e293b; background: #fff; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
              .cert-box { border: 3px double #723a91; border-radius: 10px; padding: 14px 18px; position: relative; min-height: 272mm; box-sizing: border-box; overflow: hidden; }
              .logo-watermark { position: absolute; top: 52%; left: 50%; transform: translate(-50%, -50%); width: 340px; height: auto; opacity: 0.11; pointer-events: none; z-index: 0; }
              .cert-box > *:not(.logo-watermark) { position: relative; z-index: 1; }
              .header { display: flex; justify-content: space-between; align-items: center; border-bottom: 2px solid #d4af37; padding-bottom: 8px; margin-bottom: 10px; gap: 10px; }
              .title-banner { text-align: center; background: linear-gradient(90deg, #723a91, #581c87); color: #fff; padding: 6px; border-radius: 6px; font-size: 15px; font-weight: 800; letter-spacing: 0.5px; margin-bottom: 10px; border: 1px solid #d4af37; }
              .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-bottom: 10px; font-size: 11.5px; }
              .card { border: 1px solid #e2e8f0; border-radius: 6px; padding: 8px 10px; background: rgba(250, 248, 252, 0.82); }
              .card h4 { margin: 0 0 5px 0; color: #723a91; font-size: 12px; border-bottom: 1px solid #e9d5ff; padding-bottom: 3px; }
              .row { display: flex; justify-content: space-between; margin-bottom: 3px; }
              table.fin { width: 100%; border-collapse: collapse; font-size: 11.5px; margin-bottom: 10px; background: rgba(255, 255, 255, 0.72); }
              table.fin th { background: rgba(243, 232, 255, 0.9); color: #4c1d95; border: 1px solid #cbd5e1; padding: 5px; text-align: center; }
              table.fin td { border: 1px solid #cbd5e1; padding: 6px; text-align: center; font-weight: 700; }
              .terms { font-size: 9.2px; line-height: 1.42; color: #334155; border-top: 1.5px dashed #cbd5e1; padding-top: 7px; }
              .terms ol { margin: 4px 0; padding-left: 16px; }
              .terms li { margin-bottom: 2.5px; }
              .decl { margin-top: 8px; padding: 6px 8px; background: rgba(255, 251, 235, 0.85); border: 1px solid #fde68a; border-radius: 6px; font-size: 9.8px; font-weight: 700; color: #78350f; }
              .signs { display: flex; justify-content: space-between; margin-top: 26px; font-size: 11px; font-weight: 700; }
            </style>
          </head>
          <body>
            ${dupWatermarkHtml}
            <div class="cert-box">
              <img src="${logoUrl}" alt="Watermark" class="logo-watermark" />
              <div class="header">
                <div style="display:flex; align-items:center; gap:10px;">
                  <img src="${logoUrl}" alt="Logo" style="width:58px; height:58px; object-fit:contain; flex-shrink:0;" />
                  <div>
                    <div style="font-size:17px; font-weight:900; color:#723a91; letter-spacing:0.3px;">MUTHUSISE GOLD PRODUCT PRIVATE LIMITED</div>
                    <div style="font-size:10.5px; font-weight:700; color:#92400e;">Indian Gold Company | 435, 2nd Floor, KP Road, Chettikulam Junction, Nagercoil - 629002</div>
                    <div style="font-size:10px; color:#334155; margin-top:2px;">
                      📞 <b>+91 916 2700 916</b> &nbsp;|&nbsp; ✉️ <b>admin@muthusisegold.com</b> &nbsp;|&nbsp; 🌐 <b>www.muthusisegold.com</b>
                    </div>
                    <div style="font-size:10px; color:#475569; margin-top:2px;">கிளை: <b>${br.branch_name || '-'} (${br.branch_code || '-'})</b></div>
                  </div>
                </div>
                <div style="text-align:right; flex-shrink:0;">
                  ${copyBadgeHtml}
                  <div style="font-size:10.5px; margin-top:5px;">தேதி: <b>${new Date().toLocaleDateString('en-IN')}</b></div>
                </div>
              </div>

              <div class="title-banner">RECURRING DEPOSIT CERTIFICATE / தொடர் வைப்புத் நிதிச் சான்றிதழ்</div>
              <div class="grid-2">
                <div class="card">
                  <h4>கணக்கு விவரங்கள் (Account Details)</h4>
                  <div class="row"><span>RD கணக்கு எண்:</span><b>${acc.rd_no || '-'}</b></div>
                  <div class="row"><span>திட்டம் (Scheme):</span><b>${sch.scheme_name || '-'} (${sch.scheme_code || '-'})</b></div>
                  <div class="row"><span>தொடங்கிய தேதி:</span><b>${acc.start_date || (acc.created_at || '').slice(0,10) || '-'}</b></div>
                  <div class="row"><span>முதிர்வுத் தேதி:</span><b>${computedMaturityDate}</b></div>
                </div>
                <div class="card">
                  <h4>வாடிக்கையாளர் & வாரிசு விவரங்கள் (Customer & Nominee)</h4>
                  <div class="row"><span>பெயர்:</span><b>${cust.full_name || cust.name || '-'} (ID: ${acc.customer_id || '-'})</b></div>
                  <div class="row"><span>கைபேசி:</span><b>${cust.mobile || cust.phone || '-'}</b></div>
                  <div class="row"><span>முகவரி:</span><b>${cust.address || '-'}</b></div>
                  <div class="row"><span>வாரிசுதாரர் (Nominee):</span><b>${nomineeDisplay}</b></div>
                </div>
              </div>

              <table class="fin">
                <thead>
                  <tr>
                    <th>மாதத் தவணை (Monthly)</th>
                    <th>கால அளவு (Tenure)</th>
                    <th>வட்டி விகிதம் (Interest)</th>
                    <th>மொத்த அசல் (Total Principal)</th>
                    <th>மதிப்பிடப்பட்ட வட்டி</th>
                    <th>முதிர்வுத் தொகை (Maturity Value)</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>₹${instAmt.toLocaleString('en-IN')}</td>
                    <td>${tenure} மாதங்கள்</td>
                    <td>${intRate}% p.a.</td>
                    <td>₹${totalPrincipal.toLocaleString('en-IN')}</td>
                    <td>₹${estInterest.toLocaleString('en-IN')}</td>
                    <td style="color:#723a91; font-size:13px;">₹${maturityVal.toLocaleString('en-IN')}</td>
                  </tr>
                </tbody>
              </table>

              <div class="terms">
                <div style="font-weight:800; color:#723a91; font-size:10.5px;">விதிமுறைகள் மற்றும் நிபந்தனைகள் (Terms & Conditions):</div>
                <ol>
                  <li>தங்களினால் தொடர்வைப்பு கணக்கு ஆரம்பிக்கும் போது அளிக்கப்பட்ட முகவரி மற்றும் தொடர்பு எண்ணிலேயே தொடர்பு கொள்ளப்படும். முகவரி மற்றும் தொலைபேசி எண்களில் மாறுதல் இருந்தால் உடனடியாக தெரிவித்து ஒப்புதல் சீட்டு பெறுதல் வேண்டும்.</li>
                  <li>தங்களின் வைப்பிற்கு <b>${intRate}%</b> சாதாரண வட்டி கணக்கிட்டு தங்களின் ஒப்புகையில் குறிப்பிட்டுள்ள தொகை முதிர்வின்போது அளிக்கப்படும். இதில் குறிப்பிட்டுள்ள முதிர்வு தொகையானது சரியான நேரத்தில் தாங்கள் கட்டக்கூடிய அனைத்து மாத செலுத்து தொகையினை மற்றும் தவணை செலுத்திய காலத்தினை பொறுத்தே அமையும்.</li>
                  <li>முடிவு செய்யப்பட்ட செலுத்து தொகையினை இடையில் மாற்றுவதற்கு முடியாது. பகுதி மாத தவணை செலுத்து தொகை செலுத்த முடியாது.</li>
                  <li>ஒன்றுக்கு மேற்பட்ட தவணை தொகை செலுத்த தவறி இருப்பின், அதன் பின் தாங்கள் செலுத்தும் தவணை தொகை; தவறிய முதல் மாத தொகையிலேயே வரவு வைக்கப்படும்.</li>
                  <li>தவணை தொகை செலுத்த கருணைகாலம் <b>${graceDays} நாட்கள்</b> அளிக்கப்படும். அதன் பின் செலுத்தும் அனைத்து தவணைக்கும், தவணை தவறிய முதல் நாளில் இருந்தே ஒரு நாளைக்கு ₹1000 ரூபாய்க்கு <b>₹${penaltyPer1k}</b> வீதம் அபராதம் வசூலிக்கப்படும்.</li>
                  <li><b>${lockMonths} மாதத்திற்கு</b> முன் திட்டத்தினை முடிக்க முடியாது. அதன் பின் ${lockMonths}-வது மாதம் முன்முடிப்பு செய்பவர்களுக்கு வட்டி வழங்கப்பட மாட்டாது. அதன்பின் முடிக்கும் நபர்களுக்கு கீழ் உள்ள அட்டவணைப்படி அளிக்கப்படும்:
                    <table style="width:65%; border-collapse:collapse; margin:3px 0; font-size:9px;">
                      <thead>
                        <tr style="background:#f1f5f9;">
                          <th style="border:1px solid #cbd5e1; padding:2px 6px; text-align:left;">முன்முடிப்பு காலம்</th>
                          <th style="border:1px solid #cbd5e1; padding:2px 6px; text-align:left;">வட்டி விகிதம்</th>
                        </tr>
                      </thead>
                      <tbody>${slabRowsHtml}</tbody>
                    </table>
                  </li>
                  <li>தவணை தொகையினை நிறுவனத்தின் அனைத்து கிளைகளிலும் செலுத்தலாம் அல்லது இணையம் மூலமும் செலுத்தலாம். செலுத்தும் அனைத்து தவணைக்கும் உரிய ரசீது அளிக்கப்படும்; ரசீதுகளை பாதுகாப்பது மிக அவசியம். தவறினால் அதற்குரிய கட்டணத்தினை செலுத்தி செலுத்திய அனைத்து தவணைகளின் விபரங்களை மொத்தமாக பெறலாம்.</li>
                  <li>முதிர்வு தொகையை பெறும்போது இந்த அசல் பத்திரத்தினை ஒப்படைக்க வேண்டும். பத்திரம் தொலைந்தால் எழுத்துப்பூர்வ விண்ணப்பம் மற்றும் அடையாளச் சான்றுடன் நகல் (Duplicate) பெறலாம்.</li>
                  <li>கணக்குதாரரின் காலத்திற்குப் பிறகு பத்திரத்தில் குறிப்பிட்டுள்ள வாரிசுதாரருக்கு உரிய ஆவண சரிபார்ப்பிற்குப் பின் முதிர்வு தொகை வழங்கப்படும். இந்தச் சான்றிதழ் வேறு நபருக்கு மாற்றத்தக்கதல்ல; அனைத்து சட்ட விவகாரங்களும் நாகர்கோவில் நீதிமன்ற அதிகார வரம்பிற்கு உட்பட்டவை.</li>
                </ol>
              </div>

              <div class="decl">
                மேற்கூறிய அனைத்து விதிமுறைகள் மற்றும் நிபந்தனைகளை முழுமையாக சம்மதிக்கிறேன். இந்த தொடர் வைப்பிற்கான பத்திரத்தினையும் பெற்று கொண்டேன்.
              </div>

              <div class="signs">
                <div>வாடிக்கையாளர் கையொப்பம்<br><span style="font-weight:400; font-size:9.5px;">(Customer Signature)</span></div>
                <div style="text-align:center;">கிளை மேலாளர் சரிபார்ப்பு<br><span style="font-weight:400; font-size:9.5px;">(Branch Verification)</span></div>
                <div style="text-align:right;">தலைமையக அங்கீகரிக்கப்பட்ட கையொப்பம்<br><span style="font-weight:400; font-size:9.5px;">(Authorized Signatory - HQ)</span></div>
              </div>
            </div>
            <script>window.onload = function() { window.print(); };<\/script>
          </body>
          </html>
        `);
        printWin.document.close();
      } catch (e) {
        alert("❌ RD Certificate பிழை: " + e.message);
      }
    };

    window.markRdDispatched = async function(rdId) {
      if (!confirm("இந்த RD சான்றிதழ் கிளைக்கு அனுப்பப்பட்டதாகக் குறிக்கவா?")) return;
      try {
        const res = await fetch(`/api/hq/rd-certificate/${rdId}/dispatch`, { method: 'POST' });
        if (res.ok) window.loadHqPrintServiceData();
      } catch (e) {
        alert("❌ பிழை: " + e.message);
      }
    };

    window.renderPrintServiceTable = function() {
      const tbody = document.getElementById('hqPrintServiceTbody');
      if (!tbody) return;
      const search = (document.getElementById('hqPrintSearchInput')?.value || '').trim().toLowerCase();
      const brFilter = document.getElementById('hqPrintBranchSelect')?.value || '';

      const filtered = allPrintRecords.filter(r => {
        const isPending = Number(r.certificate_print_count || 0) === 0;
        if (activeSubTab === 'PENDING' && !isPending) return false;
        if (activeSubTab === 'PRINTED' && isPending) return false;
        if (brFilter && String(r.branch_id) !== brFilter) return false;
        if (search) {
          const hay = `${r.rd_no} ${r.customer_name} ${r.customer_mobile} ${r.branch_name}`.toLowerCase();
          if (!hay.includes(search)) return false;
        }
        return true;
      });

      const pendingCount = allPrintRecords.filter(r => Number(r.certificate_print_count || 0) === 0).length;
      const printedCount = allPrintRecords.filter(r => Number(r.certificate_print_count || 0) > 0).length;

      const pBadge = document.getElementById('hqPrintPendingCount');
      const dBadge = document.getElementById('hqPrintDoneCount');
      if (pBadge) pBadge.innerText = pendingCount;
      if (dBadge) dBadge.innerText = printedCount;

      if (!filtered.length) {
        tbody.innerHTML = `<tr><td colspan="7" style="text-align:center; padding:24px; color:#64748b; font-weight:600;">இந்தப் பிரிவில் RD சான்றிதழ் பதிவுகள் எதுவும் இல்லை.</td></tr>`;
        return;
      }

      tbody.innerHTML = filtered.map(r => {
        const cnt = Number(r.certificate_print_count || 0);
        const btnHtml = cnt === 0
          ? `<button type="button" onclick="window.printHqRdCertificate(${r.id}, 0)" style="background:#16a34a; color:#fff; border:none; padding:6px 12px; border-radius:8px; font-weight:800; font-size:11.5px; cursor:pointer;">🖨️ Print Original [${r.rd_no}]</button>`
          : `<button type="button" onclick="window.printHqRdCertificate(${r.id}, ${cnt})" style="background:#dc2626; color:#fff; border:none; padding:6px 12px; border-radius:8px; font-weight:800; font-size:11.5px; cursor:pointer;">🔄 Reprint Duplicate [${r.rd_no}] (${cnt})</button>`;

        const dispatchHtml = cnt === 0
          ? `<span style="color:#94a3b8; font-size:11px;">அச்சிடப்படவில்லை</span>`
          : (r.is_dispatched_to_branch
              ? `<span style="background:#dcfce7; color:#15803d; padding:3px 8px; border-radius:6px; font-size:11px; font-weight:700;">✅ கிளைக்கு அனுப்பப்பட்டது</span>`
              : `<button type="button" onclick="window.markRdDispatched(${r.id})" style="background:#f1f5f9; color:#334155; border:1px solid #cbd5e1; padding:4px 8px; border-radius:6px; font-size:11px; font-weight:700; cursor:pointer;">📦 Sent to Branch</button>`);

        return `
          <tr style="border-bottom:1px solid #e2e8f0;">
            <td style="padding:10px; font-weight:800; color:#723a91;">${r.rd_no || '-'}</td>
            <td style="padding:10px;">${r.branch_name || '-'}</td>
            <td style="padding:10px;"><b>${r.customer_name}</b><br><span style="font-size:11px; color:#64748b;">${r.customer_mobile}</span></td>
            <td style="padding:10px;">${r.scheme_name}<br><span style="font-size:11px; color:#0f766e; font-weight:700;">₹${Number(r.installment_amount || 0).toLocaleString('en-IN')} / மாதம்</span></td>
            <td style="padding:10px;">${r.start_date || '-'}</td>
            <td style="padding:10px;">${btnHtml}</td>
            <td style="padding:10px;">${dispatchHtml}</td>
          </tr>
        `;
      }).join('');
    };

    window.loadHqPrintServiceData = async function() {
      try {
        const res = await fetch('/api/hq/print-service/rd-list');
        const out = await res.json();
        if (!res.ok) return;
        allPrintRecords = out.records || [];

        const brSel = document.getElementById('hqPrintBranchSelect');
        if (brSel && brSel.options.length <= 1 && Array.isArray(out.branches)) {
          out.branches.forEach(b => {
            const opt = document.createElement('option');
            opt.value = b.id;
            opt.textContent = `${b.branch_name} (${b.branch_code})`;
            brSel.appendChild(opt);
          });
        }
        window.renderPrintServiceTable();
      } catch (e) {}
    };

    window.openHqPrintServiceModal = function() {
      let modal = document.getElementById('hqPrintServiceModal');
      if (!modal) {
        modal = document.createElement('div');
        modal.id = 'hqPrintServiceModal';
        modal.style.cssText = "position:fixed; inset:0; background:rgba(15,23,42,0.65); z-index:10000; display:flex; align-items:center; justify-content:center; padding:16px;";
        modal.innerHTML = `
          <div style="background:#fff; width:100%; max-width:1100px; max-height:90vh; border-radius:16px; overflow:hidden; display:flex; flex-direction:column; box-shadow:0 20px 50px rgba(0,0,0,0.3); border:2px solid #d4af37;">
            <div style="background:linear-gradient(90deg, #723a91, #4c1d95); color:#fff; padding:14px 20px; display:flex; justify-content:space-between; align-items:center;">
              <div>
                <div style="font-size:16px; font-weight:900;">🖨️ HQ PRINT SERVICE — RD CERTIFICATE CENTER</div>
                <div style="font-size:11px; color:#f3e8ff;">தலைமையக ஒப்புதல் பெற்ற RD கணக்குகளுக்கு அசல் (Original) மற்றும் நகல் (Duplicate) சான்றிதழ் அச்சிடுதல்</div>
              </div>
              <button type="button" onclick="document.getElementById('hqPrintServiceModal').style.display='none'" style="background:rgba(255,255,255,0.2); color:#fff; border:none; border-radius:8px; padding:6px 12px; font-weight:800; cursor:pointer;">✕ Close</button>
            </div>

            <div style="padding:12px 20px; background:#faf8fc; border-bottom:1px solid #e2e8f0; display:flex; flex-wrap:wrap; gap:10px; align-items:center; justify-content:space-between;">
              <div style="display:flex; gap:8px;">
                <button type="button" id="subTabPendingPrint" style="padding:7px 14px; border-radius:8px; font-weight:800; font-size:12px; cursor:pointer; background:#723a91; color:#fff; border:none;">
                  🆕 அச்சிட வேண்டியவை (<span id="hqPrintPendingCount">0</span>)
                </button>
                <button type="button" id="subTabPrintedHistory" style="padding:7px 14px; border-radius:8px; font-weight:800; font-size:12px; cursor:pointer; background:#f1f5f9; color:#334155; border:1px solid #cbd5e1;">
                  📜 ஏற்கனவே அச்சிடப்பட்டவை (<span id="hqPrintDoneCount">0</span>)
                </button>
              </div>
              <div style="display:flex; gap:8px; flex-wrap:wrap;">
                <select id="hqPrintBranchSelect" onchange="window.renderPrintServiceTable()" style="padding:6px 10px; border-radius:8px; border:1px solid #cbd5e1; font-size:12px; font-weight:600;">
                  <option value="">அனைத்து கிளைகளும் (All Branches)</option>
                </select>
                <input type="text" id="hqPrintSearchInput" oninput="window.renderPrintServiceTable()" placeholder="RD எண் / பெயர் / மொபைல்..." style="padding:6px 12px; border-radius:8px; border:1px solid #cbd5e1; font-size:12px; width:220px;" />
                <button type="button" onclick="window.loadHqPrintServiceData()" style="padding:6px 10px; border-radius:8px; background:#f3e8ff; color:#723a91; border:1px solid #c084fc; font-weight:800; font-size:12px; cursor:pointer;">🔄 Refresh</button>
              </div>
            </div>

            <div style="overflow:auto; flex:1; padding:0 12px 12px 12px;">
              <table style="width:100%; border-collapse:collapse; font-size:12.5px; text-align:left; margin-top:8px;">
                <thead>
                  <tr style="background:#f3e8ff; color:#4c1d95; border-bottom:2px solid #d8b4fe;">
                    <th style="padding:10px;">RD எண்</th>
                    <th style="padding:10px;">கிளை</th>
                    <th style="padding:10px;">வாடிக்கையாளர்</th>
                    <th style="padding:10px;">திட்டம் & தவணை</th>
                    <th style="padding:10px;">தொடங்கிய தேதி</th>
                    <th style="padding:10px;">சான்றிதழ் அச்சு (Action)</th>
                    <th style="padding:10px;">கிளைக்கு அனுப்பிய நிலை</th>
                  </tr>
                </thead>
                <tbody id="hqPrintServiceTbody"></tbody>
              </table>
            </div>
          </div>
        `;
        document.body.appendChild(modal);

        document.getElementById('subTabPendingPrint').onclick = function() {
          activeSubTab = 'PENDING';
          this.style.background = '#723a91';
          this.style.color = '#fff';
          document.getElementById('subTabPrintedHistory').style.background = '#f1f5f9';
          document.getElementById('subTabPrintedHistory').style.color = '#334155';
          window.renderPrintServiceTable();
        };
        document.getElementById('subTabPrintedHistory').onclick = function() {
          activeSubTab = 'PRINTED';
          this.style.background = '#723a91';
          this.style.color = '#fff';
          document.getElementById('subTabPendingPrint').style.background = '#f1f5f9';
          document.getElementById('subTabPendingPrint').style.color = '#334155';
          window.renderPrintServiceTable();
        };
      }
      modal.style.display = 'flex';
      window.loadHqPrintServiceData();
    };

    function syncHqUiElements() {
      const isHq = isHqOrAdminUser();

      // A. Master Audit & Sync பட்டன் (Admin / HQ-க்கு மட்டும்)
      const existingAuditBtn = document.getElementById('btnSingleMasterAudit');
      if (!isHq) {
        if (existingAuditBtn) existingAuditBtn.remove();
      } else if (!existingAuditBtn) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.id = 'btnSingleMasterAudit';
        btn.innerText = '⚡ Master Audit & Sync';
        btn.style.cssText =
          "position:fixed; bottom:16px; right:16px; z-index:9999; padding:8px 14px; font-size:12px; font-weight:800; border-radius:10px; background:#723a91; color:#ffffff; border:1px solid #d4af37; box-shadow:0 4px 14px rgba(0,0,0,0.2); cursor:pointer;";
        btn.onclick = () => window.runSingleMasterAudit();
        document.body.appendChild(btn);
      }

      // B. PRINT SERVICE டேப் (மேல் மெனு பட்டையில் ADMIN-க்கு அருகில்)
      const existingPrintTab = document.getElementById('navTabPrintService');
      if (!isHq) {
        if (existingPrintTab) existingPrintTab.remove();
      } else if (!existingPrintTab) {
        const navBox = document.getElementById('navButtonsContainer');
        if (navBox && navBox.children.length > 0) {
          const tabBtn = document.createElement('button');
          tabBtn.type = 'button';
          tabBtn.id = 'navTabPrintService';
          tabBtn.innerText = '🖨️ PRINT SERVICE';
          tabBtn.className = "px-3.5 py-1.5 text-xs font-bold rounded-xl bg-purple-900 bg-opacity-40 text-purple-100 hover:bg-opacity-60 border border-purple-400";
          tabBtn.onclick = (e) => {
            e.preventDefault();
            e.stopPropagation();
            window.openHqPrintServiceModal();
          };
          navBox.appendChild(tabBtn);
        }
      }
    }

    const mo = new MutationObserver(() => syncHqUiElements());
    if (document.body) mo.observe(document.body, { childList: true, subtree: true });
    setTimeout(syncHqUiElements, 600);
    setTimeout(syncHqUiElements, 1800);
  })();

// ===== Extracted from index.html (Lines 14660 - 15093) =====
  (function initUniversalDocumentAndReceiptEngine() {
    if (window._universalDocEngineReady) return;
    window._universalDocEngineReady = true;

    function escHtml(val) {
      return String(val ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
    }

    function fmtMoney(num) {
      const n = Number(num || 0);
      return '₹' + n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }

    // 📄 பொதுவான A4 ஆவணம் & ரசீது அச்சு இயந்திரம்
    window.openUniversalDocument = function(docConfig = {}) {
      const isDuplicate = Boolean(docConfig.isDuplicate);
      const copyNo = Number(docConfig.copyNo || 1);
      const branchLabel = docConfig.branchName || document.getElementById('loggedBranchName')?.innerText || 'Branch';
      const issueDate = docConfig.date || document.getElementById('txn_date')?.value || new Date().toLocaleDateString('en-IN');
      const cust = docConfig.customer || activeCustomer || {};

      const watermarkHtml = isDuplicate
        ? `<div style="position:fixed; top:46%; left:50%; transform:translate(-50%, -50%) rotate(-32deg); font-size:74px; font-weight:900; color:rgba(220, 38, 38, 0.17); border:6px solid rgba(220, 38, 38, 0.22); padding:10px 30px; border-radius:16px; pointer-events:none; z-index:999; white-space:nowrap; letter-spacing:4px;">DUPLICATE / நகல்</div>`
        : '';

      const copyBadgeHtml = isDuplicate
        ? `<span style="background:#fee2e2; color:#b91c1c; border:1.5px solid #dc2626; padding:3px 10px; border-radius:6px; font-size:11px; font-weight:900;">DUPLICATE / நகல் (Copy #${copyNo})</span>`
        : `<span style="background:#f3e8ff; color:#581c87; border:1.5px solid #723a91; padding:3px 10px; border-radius:6px; font-size:11px; font-weight:900;">ORIGINAL</span>`;

      const itemsRowsHtml = (Array.isArray(docConfig.items) ? docConfig.items : []).map((it, i) => `
        <tr>
          <td style="border:1px solid #cbd5e1; padding:5px 7px; text-align:center;">${i + 1}</td>
          <td style="border:1px solid #cbd5e1; padding:5px 7px; font-weight:700;">${escHtml(it.name || it.item_type || '-')}</td>
          <td style="border:1px solid #cbd5e1; padding:5px 7px; text-align:center;">${escHtml(it.qty ?? it.item_count ?? it.quantity ?? '-')}</td>
          <td style="border:1px solid #cbd5e1; padding:5px 7px; text-align:right; font-family:monospace;">${it.gross_weight != null ? Number(it.gross_weight).toFixed(3) + 'g' : '-'}</td>
          <td style="border:1px solid #cbd5e1; padding:5px 7px; text-align:right; font-family:monospace; font-weight:700;">${it.net_weight != null ? Number(it.net_weight).toFixed(3) + 'g' : '-'}</td>
          <td style="border:1px solid #cbd5e1; padding:5px 7px; text-align:center;">${escHtml(it.purity || it.meta || '-')}</td>
          <td style="border:1px solid #cbd5e1; padding:5px 7px; text-align:right; font-family:monospace; font-weight:700;">${it.amount != null ? fmtMoney(it.amount) : '-'}</td>
        </tr>
      `).join('');

      const kvRowsHtml = (Array.isArray(docConfig.summaryRows) ? docConfig.summaryRows : []).map(r => `
        <div style="display:flex; justify-content:space-between; padding:4px 0; border-bottom:1px dashed #e2e8f0; font-size:12px;">
          <span style="color:#475569;">${escHtml(r.label)}</span>
          <strong style="color:#1e293b; font-family:monospace;">${escHtml(r.value)}</strong>
        </div>
      `).join('');

      const legalClausesHtml = (Array.isArray(docConfig.clauses) ? docConfig.clauses : []).map(c =>
        `<li style="margin-bottom:4px;">${c}</li>`
      ).join('');

      const win = window.open('', '_blank', 'width=920,height=1120');
      win.document.write(`
        <!DOCTYPE html>
        <html lang="ta">
        <head>
          <meta charset="UTF-8" />
          <title>${escHtml(docConfig.title || 'Document')}</title>
          <style>
            @page { size: A4 portrait; margin: 10mm; }
            body { font-family: 'Segoe UI', Arial, sans-serif; margin: 0; padding: 0; color: #1e293b; background: #fff; }
            .sheet { border: 3px double #723a91; border-radius: 10px; padding: 14px 18px; position: relative; min-height: 272mm; box-sizing: border-box; }
            .top-hdr { display: flex; justify-content: space-between; align-items: flex-start; border-bottom: 2px solid #d4af37; padding-bottom: 8px; margin-bottom: 10px; }
            .banner { background: linear-gradient(90deg, #723a91, #4c1d95); color: #fff; text-align: center; padding: 7px; border-radius: 6px; font-size: 14px; font-weight: 800; margin-bottom: 10px; border: 1px solid #d4af37; }
            .two-col { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-bottom: 10px; font-size: 11.5px; }
            .box { border: 1px solid #e2e8f0; border-radius: 8px; padding: 8px 10px; background: #faf8fc; }
            .box h4 { margin: 0 0 5px 0; color: #723a91; font-size: 12px; border-bottom: 1px solid #e9d5ff; padding-bottom: 3px; }
            table.tbl { width: 100%; border-collapse: collapse; font-size: 11px; margin-bottom: 10px; }
            table.tbl th { background: #f3e8ff; color: #4c1d95; border: 1px solid #cbd5e1; padding: 5px; text-align: center; }
            .legal-box { border: 1.5px solid #d4af37; background: #fffbeb; border-radius: 8px; padding: 9px 12px; font-size: 10px; line-height: 1.48; margin-top: 8px; }
            .signs { display: flex; justify-content: space-between; margin-top: 28px; font-size: 11px; font-weight: 700; }
          </style>
        </head>
        <body>
          ${watermarkHtml}
          <div class="sheet">
            <div class="top-hdr">
              <div>
                <div style="font-size:18px; font-weight:900; color:#723a91;">MUTHUSISE GOLD PRODUCT PRIVATE LIMITED</div>
                <div style="font-size:11px; font-weight:700; color:#92400e;">Indian Gold Company | நாகர்கோவில், கன்னியாகுமரி மாவட்டம்</div>
                <div style="font-size:10.5px; color:#475569;">கிளை: <b>${escHtml(branchLabel)}</b> | ஆவண எண்: <b>${escHtml(docConfig.refNo || '-')}</b></div>
              </div>
              <div style="text-align:right;">
                ${copyBadgeHtml}
                <div style="font-size:10.5px; margin-top:5px;">தேதி: <b>${escHtml(issueDate)}</b></div>
              </div>
            </div>

            <div class="banner">${escHtml(docConfig.title || 'OFFICIAL DOCUMENT / RECEIPT')}</div>

            <div class="two-col">
              <div class="box">
                <h4>வாடிக்கையாளர் விவரங்கள் (Customer Details)</h4>
                <div>பெயர்: <b>${escHtml(cust.name || cust.full_name || '-')}</b></div>
                <div>கைபேசி: <b>${escHtml(cust.mobile || cust.phone || '-')}</b></div>
                <div>அடையாளச் சான்று: <b>${escHtml(cust.id_proof_type || '')} ${escHtml(cust.id_proof_no || '-')}</b></div>
                <div>முகவரி: <b>${escHtml(cust.address || '-')}</b></div>
              </div>
              <div class="box">
                <h4>பரிவர்த்தனை சுருக்கம் (Summary)</h4>
                ${kvRowsHtml || '<div>விவரங்கள் இல்லை</div>'}
              </div>
            </div>

            ${itemsRowsHtml ? `
              <table class="tbl">
                <thead>
                  <tr>
                    <th>வ.எண்</th>
                    <th>பொருள் / நடவடிக்கை</th>
                    <th>எண்ணிக்கை</th>
                    <th>மொத்த எடை</th>
                    <th>நிகர எடை</th>
                    <th>தரம் / விவரம்</th>
                    <th>தொகை</th>
                  </tr>
                </thead>
                <tbody>${itemsRowsHtml}</tbody>
              </table>
            ` : ''}

            ${legalClausesHtml ? `
              <div class="legal-box">
                <div style="font-weight:900; color:#78350f; font-size:11px; margin-bottom:4px;">${escHtml(docConfig.clausesTitle || 'உறுதிமொழி & விதிமுறைகள் (Declaration & Terms):')}</div>
                <ol style="margin:0; padding-left:16px;">${legalClausesHtml}</ol>
              </div>
            ` : ''}

            <div class="signs">
              <div>வாடிக்கையாளர் கையொப்பம்<br><span style="font-weight:400; font-size:9.5px;">(Customer Signature)</span></div>
              <div style="text-align:center;">கிளை சரிபார்ப்பு<br><span style="font-weight:400; font-size:9.5px;">(Branch Verification)</span></div>
              <div style="text-align:right;">நிறுவன அங்கீகரிக்கப்பட்ட கையொப்பம்<br><span style="font-weight:400; font-size:9.5px;">(Authorized Signatory)</span></div>
            </div>
          </div>
          <script>window.onload = function() { window.print(); };<\/script>
        </body>
        </html>
      `);
      win.document.close();
    };

    // 1️⃣ LTV 70% மேல் செல்லும் நகைக்கடன் Declaration
    window.printLtv70PlusDeclarationIfNeeded = function(opts = {}) {
      const mktVal = Number(opts.marketValue || totalGoldMarketValue || 0);
      const loanAmt = Number(opts.loanAmount || 0);
      if (mktVal <= 0 || loanAmt <= 0) return false;

      const ltvPct = (loanAmt / mktVal) * 100;
      if (ltvPct <= 70) return false;

      const loanNo = opts.loanNo || document.getElementById('loan_no')?.value || 'PROVISIONAL';
      const scheme = opts.schemeName || document.getElementById('scheme_name')?.value || '-';
      const items = Array.isArray(opts.items) ? opts.items : [];

      window.openUniversalDocument({
        docType: 'LTV_70_DECLARATION',
        refNo: loanNo,
        title: 'LTV 70% மேல் கடன் ஒப்புதல் பிரகடனம் / DECLARATION (>70% LTV PLEDGE)',
        summaryRows: [
          { label: 'கடன் எண் (Loan No)', value: loanNo },
          { label: 'திட்டம் (Scheme)', value: scheme },
          { label: 'நகைகளின் சந்தை மதிப்பு', value: fmtMoney(mktVal) },
          { label: 'வழங்கப்படும் கடன் தொகை', value: fmtMoney(loanAmt) },
          { label: 'நடைமுறை LTV சதவீதம்', value: ltvPct.toFixed(2) + '% (> 70%)' }
        ],
        items: items.map(it => ({
          name: it.item_type,
          qty: it.item_count,
          gross_weight: it.gross_weight,
          net_weight: it.net_weight,
          purity: it.purity
        })),
        clausesTitle: 'LTV 70%-க்கு மேற்பட்ட நகைக்கடன் வாடிக்கையாளர் பிரகடனம் (Customer Declaration):',
        clauses: [
          `எனது நகைகளின் அன்றைய சந்தை மதிப்பு <b>${fmtMoney(mktVal)}</b> என மதிப்பிடப்பட்ட நிலையில், எனது சொந்த விருப்பம் மற்றும் தேவையின் அடிப்படையில் <b>${ltvPct.toFixed(2)}% LTV</b> அளவிற்கு <b>${fmtMoney(loanAmt)}</b> கடன் தொகையைப் பெறுகிறேன்.`,
          `தங்கத்தின் சந்தை விலையில் ஏற்ற இறக்கம் ஏற்பட்டாலோ அல்லது வட்டி/கால அவகாசம் நீடித்தாலோ, திட்ட விதிமுறைகளின்படி உரிய வட்டி மற்றும் அசலைச் செலுத்தி நகையை மீட்டுக்கொள்ள முழுப் பொறுப்பேற்கிறேன்.`,
          `இந்தப் பிரகடனத்தில் உள்ள அனைத்து விவரங்களும் உண்மையானவை என உறுதி அளித்து கையொப்பமிடுகிறேன்.`
        ]
      });
      return true;
    };

    // 2️⃣ நகை வாங்கும் (GP) சட்டப் பாதுகாப்பு ஆவணம்
    window.printGoldPurchaseLegalDocument = function(gpData = {}) {
      const gpNo = gpData.gpNo || document.getElementById('gp_no')?.value || 'GP-DOC';
      const items = Array.isArray(gpData.items) ? gpData.items : [];
      const totalAmt = Number(gpData.totalAmount || 0);
      const totalNetWt = Number(gpData.totalNetWeight || 0);

      window.openUniversalDocument({
        docType: 'GOLD_PURCHASE_LEGAL',
        refNo: gpNo,
        title: 'நகை கொள்முதல் சட்ட ஒப்பந்தம் & ரசீது / GOLD PURCHASE DECLARATION & RECEIPT',
        summaryRows: [
          { label: 'GP ரசீது எண்', value: gpNo },
          { label: 'மொத்த நகைகளின் எண்ணிக்கை', value: String(items.length) },
          { label: 'மொத்த நிகர எடை', value: totalNetWt.toFixed(3) + ' g' },
          { label: 'மொத்தக் கொள்முதல் தொகை', value: fmtMoney(totalAmt) }
        ],
        items: items.map(it => ({
          name: it.item_type,
          qty: it.quantity || it.item_count || 1,
          gross_weight: it.gross_weight,
          net_weight: it.net_weight,
          purity: it.purity,
          amount: it.item_amount
        })),
        clausesTitle: 'சட்டப் பாதுகாப்பு உறுதிமொழிகள் (Legal Ownership & Indemnity Clauses):',
        clauses: [
          `கீழே குறிப்பிட்டுள்ள தங்க நகைகள் எனது <b>முழுச் சொந்த உடைமை (Absolute Ownership)</b> என்றும், இவற்றின் மீது எந்த வங்கி, அடகுக் கடை, நிதி நிறுவனம் அல்லது மூன்றாம் நபரின் உரிமையோ, அடமானமோ, கடனோ, நீதிமன்றத் தடையோ இல்லை என்றும் உறுதி கூறுகிறேன்.`,
          `இந்த நகைகளை நான் எனது சுய விருப்பத்தின் பேரிலேயே <b>Muthusise Gold Product Private Limited</b> நிறுவனத்திற்கு முழு விலைக்கு விற்பனை செய்து, <b>${fmtMoney(totalAmt)}</b> தொகையை முழுமையாகப் பெற்றுக்கொண்டேன்; இனி இந்த நகைகள் மீது எனக்கு எந்த உரிமையும் இல்லை.`,
          `இந்த நகைகளின் உரிமை, அசல்/தரம் அல்லது சட்டப்பூர்வத் தன்மை குறித்து எதிர்காலத்தில் காவல்துறை, அரசு அல்லது மூன்றாம் நபரிடமிருந்து எந்தப் புகார், வழக்கு அல்லது சட்டச் சிக்கல் எழுந்தாலும், அதற்கு நானே முழுப் பொறுப்பேற்று நிறுவனத்திற்கு ஏற்படும் அனைத்து இழப்புகளையும் செலவுகளையும் ஈடுசெய்து பாதுகாப்பேன் (Full Indemnity).`,
          `இந்த ஆவணத்தில் உள்ள அனைத்து விவரங்களும் உண்மையானவை என உறுதி அளித்து கையொப்பமிடுகிறேன்.`
        ]
      });
    };

    // 3️⃣ பொதுவான ரசீது மையம் (LOAN, GS, GSS, RD, SI)
    window.printModuleReceipt = function(moduleName, receiptMeta = {}) {
      const mod = String(moduleName || 'LOAN').toUpperCase();
      const titleMap = {
        'LOAN': 'நகைக்கடன் பரிவர்த்தனை ரசீது / GOLD LOAN RECEIPT',
        'GS': 'நகை விற்பனை ரசீது / GOLD SALES INVOICE & RECEIPT',
        'GSS': 'நகை சேமிப்புத் திட்ட ரசீது / GSS INSTALLMENT & MATURITY RECEIPT',
        'RD': 'தொடர்வைப்புத் திட்ட ரசீது / RD INSTALLMENT & MATURITY RECEIPT',
        'SI': 'நிலையான முதலீடு ரசீது / SI INVESTMENT & PAYOUT RECEIPT'
      };

      window.openUniversalDocument({
        docType: mod + '_RECEIPT',
        refNo: receiptMeta.refNo || '-',
        title: receiptMeta.customTitle || titleMap[mod] || (mod + ' RECEIPT'),
        isDuplicate: Boolean(receiptMeta.isDuplicate),
        copyNo: Number(receiptMeta.copyNo || 1),
        summaryRows: receiptMeta.summaryRows || [],
        items: receiptMeta.items || [],
        clausesTitle: 'ரசீது விதிமுறைகள் (Receipt Terms):',
        clauses: receiptMeta.clauses || [
          'இந்த ரசீது கணினி வழியாக உருவாக்கப்பட்டது; தொகை மற்றும் விவரங்களைப் பெற்றுக்கொண்டவுடன் சரிபார்த்துக் கொள்ளவும்.',
          'எதிர்காலக் கணக்கு மற்றும் முதிர்வு/முடிப்பு நடவடிக்கைகளுக்கு இந்த ரசீதைப் பாதுகாப்பாக வைத்திருக்கவும்.'
        ]
      });
    };

    // 4️⃣ அடகு / வட்டி / பகுதி அசல் / கடன் முடிப்பு ரசீது
    window.printLoanActionReceipt = function(loanMeta = {}) {
      const actionType = String(loanMeta.actionType || 'NEW_LOAN').toUpperCase();
      const loanNo = loanMeta.loanNo || '-';
      const rows = [{ label: 'கடன் எண் (Loan No)', value: loanNo }];

      if (actionType === 'NEW_LOAN') {
        if (loanMeta.schemeName) rows.push({ label: 'திட்டம் (Scheme)', value: loanMeta.schemeName });
        rows.push({ label: 'கடன் தொகை (Loan Amount)', value: fmtMoney(loanMeta.loanAmount) });
        rows.push({ label: 'Processing கட்டணம்', value: fmtMoney(loanMeta.chargesAmount) });
      } else {
        const typeLabelMap = {
          'INTEREST': 'வட்டி வரவு (Interest Only)',
          'PART_PRINCIPAL': 'பகுதி அசல் + வட்டி (Part Payment)',
          'FULL_CLOSURE': 'முழு கடன் முடிப்பு (Full Closure)'
        };
        rows.push({ label: 'நடவடிக்கை வகை', value: typeLabelMap[actionType] || actionType });
        if (loanMeta.daysCalculated != null) rows.push({ label: 'கணக்கிட்ட நாட்கள்', value: `${loanMeta.daysCalculated} நாட்கள் (${loanMeta.rateApplied || 12}% p.a)` });
        rows.push({ label: 'செலுத்திய வட்டி', value: fmtMoney(loanMeta.interestPaid) });
        if (Number(loanMeta.discountAmount || 0) > 0) rows.push({ label: 'வட்டி தள்ளுபடி (Rebate)', value: fmtMoney(loanMeta.discountAmount) });
        const totFee = Number(loanMeta.otherCharges || 0) + Number(loanMeta.auctionCharges || 0);
        if (totFee > 0) rows.push({ label: 'இதர / ஏலக் கட்டணம்', value: fmtMoney(totFee) });
        rows.push({ label: 'குறைத்த அசல்', value: fmtMoney(loanMeta.principalPaid) });
        if (loanMeta.newBalance != null) {
          rows.push({
            label: 'புதிய நிலுவை அசல்',
            value: actionType === 'FULL_CLOSURE' || Number(loanMeta.newBalance) === 0 ? '₹0.00 (CLOSED)' : fmtMoney(loanMeta.newBalance)
          });
        }
      }

      window.printModuleReceipt('LOAN', {
        refNo: loanNo,
        customTitle: actionType === 'NEW_LOAN'
          ? 'புதிய நகைக்கடன் ரசீது / NEW GOLD LOAN RECEIPT'
          : 'நகைக்கடன் வட்டி / வரவு ரசீது / LOAN PAYMENT RECEIPT',
        summaryRows: rows,
        items: loanMeta.items || []
      });
    };

    // 5️⃣ நகை விற்பனை (GS) ரசீது
    window.printGoldSaleReceipt = function(gsMeta = {}) {
      const gsNo = gsMeta.gsNo || 'GS-RECEIPT';
      window.printModuleReceipt('GS', {
        refNo: gsNo,
        summaryRows: [
          { label: 'GS ரசீது எண்', value: gsNo },
          { label: 'நகை டேக் எண் (Tag No)', value: gsMeta.itemTagNo || '-' },
          { label: 'தங்க மதிப்பு (Gold Value)', value: fmtMoney(gsMeta.goldValue) },
          { label: 'செய்கூலி (Making Charge)', value: fmtMoney(gsMeta.makingCharge) },
          { label: 'GST தொகை', value: fmtMoney(gsMeta.gstAmount) },
          { label: 'மொத்த விற்பனைத் தொகை', value: fmtMoney(gsMeta.totalSaleAmount) }
        ],
        items: [{
          name: gsMeta.itemType || 'Gold Ornament',
          qty: 1,
          net_weight: gsMeta.netWeight,
          purity: gsMeta.purity,
          amount: gsMeta.totalSaleAmount
        }]
      });
    };

    // 🎯 Add to Cart / GP / GS சேர்க்கும்போது தானாக இணைத்தல்
    const origSubmitPawn = window.submitPawnToDatabase;
    if (typeof origSubmitPawn === 'function') {
      window.submitPawnToDatabase = async function(...args) {
        const loanAmt = Number(document.getElementById('loan_amount')?.value || 0);
        const chgAmt = Number(document.getElementById('charges_amount')?.value || 0);
        const schemeName = document.getElementById('scheme_name')?.value || '';
        const mktVal = Number(typeof totalGoldMarketValue !== 'undefined' ? totalGoldMarketValue : 0);
        const itemsCopy = Array.isArray(typeof ornamentList !== 'undefined' ? ornamentList : null) ? [...ornamentList] : [];

        const res = await origSubmitPawn.apply(this, args);

        if (mktVal > 0 && loanAmt > 0 && (loanAmt / mktVal) * 100 > 70) {
          window.printLtv70PlusDeclarationIfNeeded({
            marketValue: mktVal,
            loanAmount: loanAmt,
            schemeName: schemeName,
            items: itemsCopy
          });
        } else if (loanAmt > 0 && itemsCopy.length > 0) {
          if (confirm("புதிய நகைக்கடன் ரசீதை (Loan Receipt) இப்போது அச்சிட வேண்டுமா?")) {
            window.printLoanActionReceipt({
              actionType: 'NEW_LOAN',
              loanNo: 'PROVISIONAL',
              schemeName: schemeName,
              loanAmount: loanAmt,
              chargesAmount: chgAmt,
              items: itemsCopy
            });
          }
        }
        return res;
      };
    }

    const origAddRepayCart = window.addRepaymentItemToCart;
    if (typeof origAddRepayCart === 'function') {
      window.addRepaymentItemToCart = async function(...args) {
        const actType = document.getElementById('rep_action_type')?.value || 'INTEREST';
        const lNo = document.getElementById('rep_loan_no')?.value || '-';
        const intPaid = Number(document.getElementById('rep_input_interest')?.value || 0);
        const discAmt = Number(document.getElementById('rep_input_discount')?.value || 0);
        const otherChg = Number(document.getElementById('rep_input_other_charges')?.value || 0);
        const aucChg = Number(document.getElementById('rep_input_auction_charges')?.value || 0);
        const prinPaid = Number(document.getElementById('rep_input_principal')?.value || 0);
        const maxPrin = Number(currentRepayLoanObj?._principal || 0);

        const res = await origAddRepayCart.apply(this, args);

        if (confirm(`${lNo} கடன் நடவடிக்கை ரசீதை (Receipt) இப்போது அச்சிட வேண்டுமா?`)) {
          window.printLoanActionReceipt({
            actionType: actType,
            loanNo: lNo,
            daysCalculated: currentRepayLoanObj?._calcDays,
            rateApplied: currentRepayLoanObj?._annualRate,
            interestPaid: intPaid,
            discountAmount: discAmt,
            otherCharges: otherChg,
            auctionCharges: aucChg,
            principalPaid: prinPaid,
            newBalance: Math.max(0, maxPrin - prinPaid)
          });
        }
        return res;
      };
    }

    const origAddGpCart = window.addGoldPurchaseToCart;
    if (typeof origAddGpCart === 'function') {
      window.addGoldPurchaseToCart = async function(...args) {
        const gpNoVal = document.getElementById('gp_no')?.value || 'GP-DOC';
        const itemsCopy = Array.isArray(typeof gpOrnamentList !== 'undefined' ? gpOrnamentList : null) ? [...gpOrnamentList] : [];
        const totalAmt = itemsCopy.reduce((s, x) => s + Number(x.item_amount || 0), 0);
        const totalNetWt = itemsCopy.reduce((s, x) => s + Number(x.net_weight || 0), 0);

        const res = await origAddGpCart.apply(this, args);

        if (itemsCopy.length > 0 && totalAmt > 0) {
          if (confirm("நகை வாங்கும் (GP) சட்டப் பாதுகாப்பு ஒப்பந்த ஆவணத்தை (Legal Declaration) இப்போது அச்சிட வேண்டுமா?")) {
            window.printGoldPurchaseLegalDocument({
              gpNo: gpNoVal,
              items: itemsCopy,
              totalAmount: totalAmt,
              totalNetWeight: totalNetWt
            });
          }
        }
        return res;
      };
    }

    const origAddGsCart = window.addGoldSaleToCart;
    if (typeof origAddGsCart === 'function') {
      window.addGoldSaleToCart = function(...args) {
        const gsNoVal = document.getElementById('gs_no')?.value || 'GS-DOC';
        const selItem = typeof selectedGsStockItem !== 'undefined' ? selectedGsStockItem : null;
        const calcObj = selItem?._calc || {};

        const res = origAddGsCart.apply(this, args);

        if (selItem) {
          if (confirm(`நகை விற்பனை ரசீதை (${gsNoVal}) இப்போது அச்சிட வேண்டுமா?`)) {
            window.printGoldSaleReceipt({
              gsNo: gsNoVal,
              itemTagNo: selItem.item_tag_no,
              itemType: selItem.item_type,
              purity: selItem.purity,
              netWeight: selItem.net_weight,
              goldValue: calcObj.goldVal,
              makingCharge: calcObj.mc,
              gstAmount: calcObj.gstAmt,
              totalSaleAmount: calcObj.totalSale
            });
          }
        }
        return res;
      };
    }
  })();

// ===== Extracted from index.html (Lines 15094 - 15161) =====
  (function enforceExactProcessingFeeCalculation() {
    if (window._exactProcFeeReady) return;
    window._exactProcFeeReady = true;

    function computeExactPledgeFee() {
      const chargesInput = document.getElementById('charges_amount');
      const loanInput = document.getElementById('loan_amount');
      if (!chargesInput || !loanInput) return 0;

      const schemeName = document.getElementById('scheme_name')?.value;
      const sch = currentSelectedScheme || (Array.isArray(schemesCache) ? schemesCache.find(s => s.scheme_name === schemeName) : null);
      if (!sch) return 0;

      const currentLoanAmt = parseFloat(loanInput.value) || 0;
      const pType = String(sch.processing_charge_type || 'PLEDGE').toUpperCase();

      if (pType !== 'PLEDGE' && pType !== 'BOTH') {
        chargesInput.value = 0;
        return 0;
      }

      const calcMode = String(sch.pledge_charge_calc || sch.processing_charge_calc || 'AMOUNT').toUpperCase();
      const calcVal = parseFloat(sch.pledge_charge_value ?? sch.processing_charge_value ?? 0) || 0;

      if (currentLoanAmt <= 0 || calcVal <= 0) {
        chargesInput.value = 0;
        return 0;
      }

      let fee = 0;
      if (calcMode === 'AMOUNT') {
        fee = calcVal;
      } else {
        fee = (currentLoanAmt * calcVal) / 100;
      }

      // தசம எண்களை முழு எண்ணாக (Round) மாற்றுதல் (எ.கா: 58.01 -> 58, 58.60 -> 59)
      const cleanFee = Math.round(fee);
      chargesInput.value = cleanFee;
      return cleanFee;
    }

    window.recalculatePledgeCharge = function() {
      return computeExactPledgeFee();
    };

    document.addEventListener('input', function(e) {
      if (e.target && e.target.id === 'loan_amount') {
        computeExactPledgeFee();
      }
    }, true);

    document.addEventListener('change', function(e) {
      if (e.target && (e.target.id === 'loan_amount' || e.target.id === 'scheme_name')) {
        setTimeout(computeExactPledgeFee, 30);
      }
    }, true);

    const origSubmitPawn = window.submitPawnToDatabase;
    if (typeof origSubmitPawn === 'function') {
      window.submitPawnToDatabase = async function(...args) {
        computeExactPledgeFee();
        return origSubmitPawn.apply(this, args);
      };
    }
  })();

// ===== Extracted from index.html (Lines 15162 - 15261) =====
  (function initIdleAndCloseAutoLogout() {
    if (window._idleAndCloseAutoLogoutReady) return;
    window._idleAndCloseAutoLogoutReady = true;

    const IDLE_TIMEOUT_MS = 15 * 60 * 1000; // 15 நிமிடங்கள்
    const SESSION_ACTIVE_KEY = 'gold_app_tab_active';
    const REFRESH_FLAG_KEY = 'gold_app_page_refreshing';
    let idleTimerId = null;

    function isUserLoggedIn() {
      return Boolean(window.currentUser || localStorage.getItem('gold_app_user'));
    }

    function performAutoLogout(reasonText) {
      if (idleTimerId) {
        clearTimeout(idleTimerId);
        idleTimerId = null;
      }
      sessionStorage.removeItem(SESSION_ACTIVE_KEY);
      sessionStorage.removeItem(REFRESH_FLAG_KEY);
      localStorage.removeItem('gold_app_user');
      if (typeof window.currentUser !== 'undefined') {
        window.currentUser = null;
      }

      const loginScreen = document.getElementById('loginScreen');
      const mainDash = document.getElementById('mainDashboard');
      if (mainDash) mainDash.classList.add('hidden');
      if (loginScreen) loginScreen.classList.remove('hidden');

      if (reasonText && typeof window.alert === 'function') {
        window.alert(reasonText);
      }

      if (typeof window.handleLogout === 'function') {
        try {
          // handleLogout மறுபடியும் location.reload() செய்தாலும் gold_app_user ஏற்கனவே நீக்கப்பட்டுள்ளதால் loginScreen-ல்தான் நிற்கும்
          window.handleLogout();
        } catch (e) {}
      }
    }

    function resetIdleTimer() {
      if (idleTimerId) clearTimeout(idleTimerId);
      if (!isUserLoggedIn()) return;
      sessionStorage.setItem(SESSION_ACTIVE_KEY, '1');
      idleTimerId = setTimeout(() => {
        if (isUserLoggedIn()) {
          performAutoLogout("15 நிமிடங்களாக எந்த நடவடிக்கையும் இல்லாததால் பாதுகாப்புக் கருதி தானாகவே Logout செய்யப்பட்டது.");
        }
      }, IDLE_TIMEOUT_MS);
    }

    // 1. டேப்/பிரவுசர் புதிதாகத் திறக்கப்பட்டதா அல்லது Refresh செய்யப்பட்டதா எனச் சரிபார்த்தல்
    const wasRefreshing = sessionStorage.getItem(REFRESH_FLAG_KEY) === '1';
    const wasActiveInTab = sessionStorage.getItem(SESSION_ACTIVE_KEY) === '1';
    sessionStorage.removeItem(REFRESH_FLAG_KEY);

    if (isUserLoggedIn() && !wasRefreshing && !wasActiveInTab) {
      // முந்தைய டேப்/பிரவுசர் மூடப்பட்ட பிறகு புதிதாகத் திறக்கப்பட்டால் உடனே Logout
      performAutoLogout();
    } else if (isUserLoggedIn()) {
      sessionStorage.setItem(SESSION_ACTIVE_KEY, '1');
      resetIdleTimer();
    }

    // 2. Refresh விசைகள் (F5 / Ctrl+R) அழுத்தப்படும்போது மட்டும் Refresh கொடியை வைத்தல்
    window.addEventListener('keydown', (e) => {
      if (e.key === 'F5' || ((e.ctrlKey || e.metaKey) && String(e.key).toLowerCase() === 'r')) {
        sessionStorage.setItem(REFRESH_FLAG_KEY, '1');
      }
      resetIdleTimer();
    }, true);

    // 3. பயனர் செயல்பாடுகளைக் கண்காணித்து 15 நிமிட டைமரை Reset செய்தல்
    ['mousedown', 'mousemove', 'click', 'scroll', 'touchstart', 'wheel'].forEach(evtName => {
      window.addEventListener(evtName, resetIdleTimer, { passive: true, capture: true });
    });

    // 4. டேப்/பிரவுசர் மூடப்படும்போது செஷனை நீக்குதல்
    window.addEventListener('pagehide', () => {
      if (sessionStorage.getItem(REFRESH_FLAG_KEY) !== '1') {
        sessionStorage.removeItem(SESSION_ACTIVE_KEY);
        localStorage.removeItem('gold_app_user');
      }
    });

    // லாகின் ஆன பிறகு டைமரைத் தொடங்க `showDashboard` உடன் இணைத்தல்
    const origShowDashboard = window.showDashboard;
    if (typeof origShowDashboard === 'function') {
      window.showDashboard = function() {
        const res = origShowDashboard.apply(this, arguments);
        sessionStorage.setItem(SESSION_ACTIVE_KEY, '1');
        resetIdleTimer();
        return res;
      };
    }
  })();

// ===== Extracted from index.html (Lines 15262 - 15570) =====
  (function initFloatingLoanReminderDock() {
    if (window._floatingReminderDockReady) return;
    window._floatingReminderDockReady = true;

    let allReminders = [];
    let activeRemTab = 'ALL';
    let isDockExpanded = false;

    const origEditScheme = window.editScheme;
    if (typeof origEditScheme === 'function') {
      window.editScheme = function(id) {
        origEditScheme.apply(this, arguments);
        const s = (schemesCache || []).find(item => item.id === id);
        const el = document.getElementById('sch_reminder_days');
        if (el && s) el.value = s.reminder_days ?? 30;
      };
    }

    const origResetScheme = window.resetSchemeForm;
    if (typeof origResetScheme === 'function') {
      window.resetSchemeForm = function() {
        origResetScheme.apply(this, arguments);
        const el = document.getElementById('sch_reminder_days');
        if (el) el.value = 30;
      };
    }

    const origFetch = window.fetch;
    window.fetch = async function(url, options = {}) {
      const uStr = typeof url === 'string' ? url : (url?.url || '');
      if ((uStr.includes('/api/admin/scheme/create') || uStr.includes('/api/admin/scheme/')) && options?.body) {
        try {
          const bodyObj = JSON.parse(options.body);
          const remEl = document.getElementById('sch_reminder_days');
          bodyObj.reminder_days = parseInt(remEl?.value) || 30;
          options = { ...options, body: JSON.stringify(bodyObj) };
        } catch (e) {}
      }
      return origFetch.call(this, url, options);
    };

    const dockWrap = document.createElement('div');
    dockWrap.id = 'floatingReminderDockWrap';
    dockWrap.style.cssText = 'position:fixed; bottom:18px; left:18px; z-index:99990; font-family:system-ui,-apple-system,sans-serif; display:none;';
    dockWrap.innerHTML = `
      <button type="button" id="remDockPillBtn" style="display:none; align-items:center; gap:8px; background:linear-gradient(135deg,#240538 0%,#723a91 100%); color:#fff; border:2px solid #d4af37; padding:10px 16px; border-radius:9999px; box-shadow:0 10px 25px rgba(36,5,56,0.4); font-size:12px; font-weight:900; cursor:pointer;">
        <span>📞 வட்டி / கடன் நினைவூட்டல்:</span>
        <span id="remPillBadge" style="background:#f7dc7c; color:#240538; padding:2px 8px; border-radius:9999px; font-weight:900;">0</span>
        <span style="font-size:10px; color:#f3e8ff;">▲ திற</span>
      </button>

      <div id="remDockPanel" style="display:none; width:430px; max-width:94vw; max-height:78vh; background:#fff; border:2px solid #723a91; border-top:4px solid #d4af37; border-radius:20px; box-shadow:0 20px 45px rgba(0,0,0,0.35); flex-direction:column; overflow:hidden;">
        <div style="background:linear-gradient(135deg,#240538 0%,#723a91 100%); color:#fff; padding:11px 14px; display:flex; justify-content:space-between; align-items:center; border-bottom:1.5px solid #d4af37;">
          <div>
            <div style="font-size:13px; font-weight:900; color:#f7dc7c;">📞 வட்டி & கடன் காலம் நினைவூட்டல்</div>
            <div style="font-size:10px; color:#f3e8ff;">அழைத்துப் பதிவு செய்க • வாடிக்கையாளர் வந்தால் சுருக்கவும்</div>
          </div>
          <div style="display:flex; gap:6px;">
            <button type="button" id="btnRefreshReminders" title="புதுப்பி" style="background:rgba(255,255,255,0.18); color:#fff; border:none; border-radius:8px; padding:4px 8px; font-size:11px; font-weight:800; cursor:pointer;">🔄</button>
            <button type="button" id="btnMinimizeReminderDock" title="மினிமைஸ் செய்" style="background:#f7dc7c; color:#240538; border:none; border-radius:8px; padding:4px 10px; font-size:11px; font-weight:900; cursor:pointer;">— மினிமைஸ்</button>
          </div>
        </div>
        <div id="remTabsBar" style="display:flex; gap:4px; padding:8px 10px; background:#faf5ff; border-bottom:1px solid #e9d5ff; font-size:10.5px; font-weight:800; flex-wrap:wrap;"></div>
        <div id="remCardsList" style="flex:1; overflow-y:auto; padding:10px; display:flex; flex-direction:column; gap:8px; background:#f8fafc;"></div>
      </div>
    `;
    document.body.appendChild(dockWrap);

    function setDockState(expand) {
      isDockExpanded = expand;
      const pill = document.getElementById('remDockPillBtn');
      const panel = document.getElementById('remDockPanel');
      if (!pill || !panel) return;
      if (expand) {
        pill.style.display = 'none';
        panel.style.display = 'flex';
      } else {
        panel.style.display = 'none';
        pill.style.display = 'inline-flex';
      }
    }

    document.getElementById('remDockPillBtn').onclick = () => setDockState(true);
    document.getElementById('btnMinimizeReminderDock').onclick = () => setDockState(false);
    document.getElementById('btnRefreshReminders').onclick = () => loadDailyReminders(true);

    const origSelectCust = window.selectCustomer;
    if (typeof origSelectCust === 'function') {
      window.selectCustomer = async function(cust) {
        setDockState(false);
        return origSelectCust.apply(this, arguments);
      };
    }

    const origResetCust = window.resetCustomer;
    if (typeof origResetCust === 'function') {
      window.resetCustomer = function() {
        const res = origResetCust.apply(this, arguments);
        loadDailyReminders(false).then(() => {
          if (allReminders.length > 0) setDockState(true);
        });
        return res;
      };
    }

    async function loadDailyReminders(forceOpen = false) {
      const u = window.currentUser || JSON.parse(localStorage.getItem('gold_app_user') || 'null');
      const isPermitted = Boolean(u && u.permissions?.can_view_loan_reminders === true);

      if (!isPermitted) {
        dockWrap.style.display = 'none';
        return;
      }
      dockWrap.style.display = 'block';

      const branchId = parseInt(document.getElementById('active_branch_id')?.value) || u.branch_id || 1;
      const dateStr = document.getElementById('txn_date')?.value || new Date().toISOString().split('T')[0];

      try {
        const res = await origFetch(`/api/branch/daily-reminders?branch_id=${branchId}&date_str=${dateStr}&t=${Date.now()}`);
        const out = await res.json();
        if (!res.ok) return;

        allReminders = out.reminders || [];
        const counts = out.counts || {};
        document.getElementById('remPillBadge').innerText = allReminders.length;

        renderReminderTabs(counts);
        renderReminderCards();

        const hasActiveCust = Boolean(window.activeCustomer && window.activeCustomer.id);
        if (forceOpen) {
          setDockState(true);
        } else if (!hasActiveCust && allReminders.length > 0 && !window._remInitialShown) {
          window._remInitialShown = true;
          setDockState(true);
        } else if (!isDockExpanded) {
          setDockState(false);
        }
      } catch (e) {}
    }

    function renderReminderTabs(counts) {
      const bar = document.getElementById('remTabsBar');
      if (!bar) return;
      const tabs = [
        { k: 'ALL', lbl: `அனைத்தும் (${allReminders.length})` },
        { k: 'INTEREST_DUE', lbl: `💰 வட்டி (${counts.INTEREST_DUE || 0})` },
        { k: 'TENURE_EXPIRING', lbl: `⏰ கடன் முடிவு (${counts.TENURE_EXPIRING || 0})` },
        { k: 'LETTER_NOTICE', lbl: `✉️ கடிதம் (${counts.LETTER_NOTICE || 0})` }
      ];
      bar.innerHTML = tabs.map(t => {
        const active = activeRemTab === t.k;
        return `<button type="button" onclick="window._setRemTab('${t.k}')" style="padding:4px 8px; border-radius:8px; border:1px solid #c084fc; cursor:pointer; background:${active ? '#723a91' : '#fff'}; color:${active ? '#fff' : '#4c1d95'};">${t.lbl}</button>`;
      }).join('');
    }

    window._setRemTab = function(k) {
      activeRemTab = k;
      renderReminderCards();
    };

    function renderReminderCards() {
      const listEl = document.getElementById('remCardsList');
      if (!listEl) return;
      const filtered = activeRemTab === 'ALL'
        ? allReminders
        : allReminders.filter(r => r.category === activeRemTab);

      if (filtered.length === 0) {
        listEl.innerHTML = `<div style="text-align:center; padding:24px; color:#64748b; font-size:12px; font-weight:700;">✅ இந்தப் பிரிவில் அழைக்க வேண்டிய வாடிக்கையாளர்கள் இல்லை</div>`;
        return;
      }

      listEl.innerHTML = filtered.map(r => {
        let catBadge = `<span style="background:#fef3c7; color:#92400e; padding:2px 6px; border-radius:6px; font-size:10px; font-weight:800;">💰 வட்டி நிலுவை (${r.days_since_interest} நாள்)</span>`;
        if (r.category === 'TENURE_EXPIRING') {
          const dTxt = r.days_to_maturity < 0 ? `${Math.abs(r.days_to_maturity)} நாள் தாண்டியது` : `${r.days_to_maturity} நாளில் முடிகிறது`;
          catBadge = `<span style="background:#fee2e2; color:#b91c1c; padding:2px 6px; border-radius:6px; font-size:10px; font-weight:900;">⏰ கடன் காலம் (${dTxt})</span>`;
        } else if (r.category === 'LETTER_NOTICE') {
          catBadge = `<span style="background:#fce7f3; color:#9d174d; padding:2px 6px; border-radius:6px; font-size:10px; font-weight:900;">✉️ கடிதம் அனுப்ப வேண்டும் (${r.no_answer_count}x No Answer)</span>`;
        }

        return `
          <div style="background:#fff; border:1.5px solid #e2e8f0; border-left:4px solid #723a91; border-radius:14px; padding:10px; font-size:11.5px; box-shadow:0 2px 6px rgba(0,0,0,0.04);">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:4px; margin-bottom:4px;">
              <span style="font-family:monospace; font-weight:900; color:#723a91; font-size:12.5px;">${r.loan_no}</span>
              ${catBadge}
            </div>
            <div style="display:flex; justify-content:space-between; align-items:center;">
              <b style="color:#0f172a; font-size:12.5px;">${r.customer_name}</b>
              <a href="tel:${r.customer_mobile}" style="background:#ecfdf5; color:#047857; border:1px solid #6ee7b7; padding:2px 8px; border-radius:8px; font-family:monospace; font-weight:900; text-decoration:none;">📞 ${r.customer_mobile}</a>
            </div>
            <div style="color:#475569; font-size:10.5px; margin-top:4px;">
              அசல்: <b>₹${Number(r.principal).toLocaleString('en-IN')}</b> | கடைசி வட்டி: <b>${r.last_interest_date}</b> | முடிவு: <b>${r.maturity_date}</b>
            </div>
            ${r.last_remark ? `<div style="font-size:10px; color:#6b21a8; background:#faf5ff; padding:3px 6px; border-radius:6px; margin-top:4px;">📝 முந்தைய குறிப்பு: ${r.last_remark}</div>` : ''}

            <div style="display:grid; grid-template-columns:repeat(4,1fr); gap:4px; margin-top:8px;">
              <button type="button" onclick="window._recordReminderCall(${r.loan_id}, 'PROMISED')" style="background:#059669; color:#fff; border:none; border-radius:7px; padding:5px 3px; font-size:10px; font-weight:800; cursor:pointer;">✅ வருவார்</button>
              <button type="button" onclick="window._recordReminderCall(${r.loan_id}, 'RENEWAL_AGREED')" style="background:#7c3aed; color:#fff; border:none; border-radius:7px; padding:5px 3px; font-size:10px; font-weight:800; cursor:pointer;">🔄 மாற்றுவார்</button>
              <button type="button" onclick="window._recordReminderCall(${r.loan_id}, 'NO_ANSWER')" style="background:#d97706; color:#fff; border:none; border-radius:7px; padding:5px 3px; font-size:10px; font-weight:800; cursor:pointer;">📵 எடுக்கல</button>
              <button type="button" onclick="window._printAndLogReminderLetter(${r.loan_id})" style="background:#e11d48; color:#fff; border:none; border-radius:7px; padding:5px 3px; font-size:10px; font-weight:800; cursor:pointer;">✉️ கடிதம்</button>
            </div>
          </div>
        `;
      }).join('');
    }

    window._recordReminderCall = async function(loanId, outcome) {
      const rem = allReminders.find(x => x.loan_id === loanId);
      if (!rem) return;

      let promisedDate = null;
      if (outcome === 'PROMISED' || outcome === 'RENEWAL_AGREED') {
        const defDate = new Date(Date.now() + 3 * 86400000).toISOString().split('T')[0];
        const pInput = prompt(`${rem.customer_name} (${rem.loan_no}) வருவதாகச் சொன்ன தேதியை உள்ளிடவும் (YYYY-MM-DD):`, defDate);
        if (!pInput) return;
        promisedDate = pInput.trim();
      }

      const remarks = prompt("அழைப்பு குறிப்பு (Remarks - விருப்பமானது):", outcome === 'NO_ANSWER' ? 'அழைப்பு எடுக்கவில்லை' : 'தொடர்பு கொண்டு நினைவூட்டப்பட்டது') || '';
      const u = window.currentUser || JSON.parse(localStorage.getItem('gold_app_user') || '{}');
      const branchId = parseInt(document.getElementById('active_branch_id')?.value) || u.branch_id || 1;

      const res = await origFetch('/api/branch/log-reminder-followup', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          branch_id: branchId,
          loan_id: rem.loan_id,
          loan_no: rem.loan_no,
          customer_id: rem.customer_id,
          followup_category: rem.category,
          outcome_status: outcome,
          promised_date: promisedDate,
          remarks: remarks,
          staff_id: u.id || 1
        })
      });
      if (res.ok) {
        loadDailyReminders(true);
      }
    };

    window._printAndLogReminderLetter = async function(loanId) {
      const rem = allReminders.find(x => x.loan_id === loanId);
      if (!rem) return;

      const refNo = prompt("தபால் / கடித எண் (Letter / Post Ref No):", `LTR/${rem.loan_no}`);
      if (!refNo) return;

      if (typeof window.openUniversalDocument === 'function') {
        window.openUniversalDocument({
          docType: 'LOAN_REMINDER_NOTICE',
          refNo: refNo,
          title: 'நகைக்கடன் வட்டி & கடன் முடிவு நினைவூட்டல் கடிதம் / REMINDER NOTICE',
          customer: {
            name: rem.customer_name,
            mobile: rem.customer_mobile,
            address: rem.customer_address
          },
          summaryRows: [
            { label: 'கடன் எண் (Loan No)', value: rem.loan_no },
            { label: 'திட்டம் (Scheme)', value: rem.scheme_name },
            { label: 'நிலுவை அசல் தொகை', value: `₹${Number(rem.principal).toLocaleString('en-IN')}` },
            { label: 'கடைசி வட்டி செலுத்திய தேதி', value: rem.last_interest_date },
            { label: 'கடன் முடிவுத் தேதி', value: rem.maturity_date }
          ],
          clausesTitle: 'அன்புடைய வாடிக்கையாளருக்கு முக்கிய அறிவிப்பு:',
          clauses: [
            `தாங்கள் நமது நிறுவனத்தில் அடகு வைத்துள்ள நகைக்கடன் எண் <b>${rem.loan_no}</b>-க்கு <b>${rem.days_since_interest} நாட்களாக</b> வட்டி நிலுவையில் உள்ளது (அல்லது கடன் காலம் முடிவடையும் நிலையில் உள்ளது).`,
            `எனவே தாங்கள் உடனடியாக நமது கிளைக்கு நேரில் வருகை தந்து நிலுவை வட்டியைச் செலுத்தவும், கடன் காலம் முடிந்திருப்பின் கணக்கை முடித்து நகையை மீட்டுக்கொள்ளவும் அல்லது புதுப்பித்து (Renewal / Re-pledge) கொள்ளவும் அன்புடன் கேட்டுக்கொள்கிறோம்.`
          ]
        });
      }

      const u = window.currentUser || JSON.parse(localStorage.getItem('gold_app_user') || '{}');
      const branchId = parseInt(document.getElementById('active_branch_id')?.value) || u.branch_id || 1;
      await origFetch('/api/branch/log-reminder-followup', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          branch_id: branchId,
          loan_id: rem.loan_id,
          loan_no: rem.loan_no,
          customer_id: rem.customer_id,
          followup_category: 'LETTER_NOTICE',
          outcome_status: 'LETTER_SENT',
          letter_ref_no: refNo,
          remarks: `கடிதம் அனுப்பப்பட்டது (${refNo})`,
          staff_id: u.id || 1
        })
      });
      loadDailyReminders(true);
    };

    const origShowDash = window.showDashboard;
    if (typeof origShowDash === 'function') {
      window.showDashboard = function() {
        const r = origShowDash.apply(this, arguments);
        setTimeout(() => loadDailyReminders(false), 800);
        return r;
      };
    }
    setTimeout(() => loadDailyReminders(false), 1500);
  })();

// ===== Extracted from index.html (Lines 15571 - 15621) =====
  (function enforce360AndBankPassbookPermissions() {
    if (window._perm360AndBankReady) return;
    window._perm360AndBankReady = true;

    function applyFeatureVisibility() {
      const u = window.currentUser || JSON.parse(localStorage.getItem('gold_app_user') || 'null');
      const perms = u?.permissions || {};
      const can360 = Boolean(perms.can_view_360_search === true);
      const canBank = Boolean(perms.can_view_bank_passbook === true);

      const btn360 = document.querySelector("button[onclick*='openMasterAudit360Modal']");
      const btnBank = document.querySelector("button[onclick*='openCompanyBankPassbookModal']");

      if (btn360) {
        btn360.classList.toggle('hidden', !can360);
        btn360.style.display = can360 ? '' : 'none';
      }

      if (btnBank) {
        btnBank.classList.toggle('hidden', !canBank);
        btnBank.style.display = canBank ? '' : 'none';
      }
    }

    const origShowDash = window.showDashboard;
    if (typeof origShowDash === 'function') {
      window.showDashboard = function() {
        const res = origShowDash.apply(this, arguments);
        setTimeout(applyFeatureVisibility, 100);
        return res;
      };
    }

    const origSwitchTab = window.switchTab;
    if (typeof origSwitchTab === 'function') {
      window.switchTab = function() {
        const res = origSwitchTab.apply(this, arguments);
        setTimeout(applyFeatureVisibility, 100);
        return res;
      };
    }

    const obs = new MutationObserver(applyFeatureVisibility);
    if (document.body) {
      obs.observe(document.body, { childList: true, subtree: true });
    }
    setTimeout(applyFeatureVisibility, 300);
    setTimeout(applyFeatureVisibility, 1200);
  })();

// ===== Extracted from index.html (Lines 15622 - 15993) =====
  (function initUnifiedMisHubAndStrictPermissions() {
    if (window._unifiedMisHubReady) return;
    window._unifiedMisHubReady = true;

    let activeMisSubSection = 'REMINDER';

    function getLoggedUserPerms() {
      const u = window.currentUser || JSON.parse(localStorage.getItem('gold_app_user') || 'null');
      if (!u) return { u: null, isSuperAdmin: false, isBranchOnly: false, perms: {} };
      const role = String(u.role_key || '').toUpperCase();
      const isSuperAdmin = (role === 'HQ_ADMIN' || role === 'ADMIN');
      const isBranchOnly = (role === 'BRANCH_STAFF' || role === 'BRANCH_MANAGER');
      return { u, isSuperAdmin, isBranchOnly, perms: u.permissions || {} };
    }

    // 1. மேல் மெனு பட்டையில் '📊 MIS' பொத்தான் மற்றும் #misTab பக்கத்தை உருவாக்குதல்
    function buildMisMenuAndPage() {
      const mainDash = document.getElementById('mainDashboard');
      const navContainer = document.getElementById('navButtonsContainer');
      if (!mainDash || !navContainer) return;

      // பழைய தவறான பெட்டி இருந்தால் நீக்குதல்
      const oldBox = document.getElementById('hqReminderMonitoringBox');
      if (oldBox) oldBox.remove();

      if (!document.getElementById('btn_misTab')) {
        const misBtn = document.createElement('button');
        misBtn.type = 'button';
        misBtn.id = 'btn_misTab';
        misBtn.innerHTML = '📊 MIS';
        misBtn.className = 'px-3.5 py-1.5 text-xs font-bold rounded-xl bg-purple-900 bg-opacity-40 text-purple-100 hover:bg-opacity-60 border border-purple-400 cursor-pointer';
        misBtn.onclick = function() {
          window.switchTab('misTab');
        };
        navContainer.appendChild(misBtn);
      }

      if (!document.getElementById('misTab')) {
        const refTab = document.getElementById('hqApprovalTab') || mainDash.lastElementChild;
        const misSec = document.createElement('div');
        misSec.id = 'misTab';
        misSec.className = 'hidden space-y-4';
        const todayStr = document.getElementById('txn_date')?.value || new Date().toISOString().split('T')[0];

        misSec.innerHTML = `
          <div class="bg-white p-5 rounded-2xl border-2 border-brand-violet shadow-sm space-y-4">
            <div class="flex flex-wrap justify-between items-center gap-2 border-b-2 border-purple-100 pb-3">
              <div>
                <h2 class="text-base font-black text-brand-violet flex items-center gap-2">
                  <span>📊</span> MIS — மேலாண்மை தகவல் & தணிக்கை மையம்
                </h2>
                <p class="text-xs text-slate-600">உங்களுக்கு அனுமதிக்கப்பட்ட MIS அறிக்கைகள் & கருவிகளைக் கீழே தேர்வு செய்து பயன்படுத்தவும்</p>
              </div>
            </div>

            <!-- MIS உள் மெனு பொத்தான்கள் (4 வசதிகள்) -->
            <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
              <button type="button" id="misCardBtn_REMINDER" onclick="window.openMisSubSection('REMINDER')" class="p-3.5 rounded-2xl border-2 border-purple-300 bg-purple-50 hover:bg-purple-100 text-left transition cursor-pointer shadow-xs">
                <div class="text-lg mb-1">📞</div>
                <div class="font-black text-brand-violet">கிளை நினைவூட்டல் கண்காணிப்பு</div>
                <div class="text-[10.5px] text-slate-600 mt-0.5">அழைப்புகள் %, வரச் சம்மதம் & கடிதங்கள்</div>
              </button>

              <button type="button" id="misCardBtn_PASSBOOK" onclick="window.openMisSubSection('PASSBOOK')" class="p-3.5 rounded-2xl border-2 border-emerald-300 bg-emerald-50 hover:bg-emerald-100 text-left transition cursor-pointer shadow-xs">
                <div class="text-lg mb-1">🏦</div>
                <div class="font-black text-emerald-900">Company Bank Passbook & Ledger</div>
                <div class="text-[10.5px] text-slate-600 mt-0.5">நிறுவன வங்கி இருப்பு & வரவு-செலவு</div>
              </button>

              <button type="button" id="misCardBtn_360" onclick="window.openMisSubSection('360')" class="p-3.5 rounded-2xl border-2 border-indigo-300 bg-indigo-50 hover:bg-indigo-100 text-left transition cursor-pointer shadow-xs">
                <div class="text-lg mb-1">🔎</div>
                <div class="font-black text-indigo-950">360° முழு பரிவர்த்தனை வரலாறு தேடல்</div>
                <div class="text-[10.5px] text-slate-600 mt-0.5">கடன் எண் / மொபைல் மூலம் முழு வரலாறு</div>
              </button>

              <button type="button" id="misCardBtn_INCENTIVE" onclick="window.openMisSubSection('INCENTIVE')" class="p-3.5 rounded-2xl border-2 border-amber-300 bg-amber-50 hover:bg-amber-100 text-left transition cursor-pointer shadow-xs">
                <div class="text-lg mb-1">🏆</div>
                <div class="font-black text-amber-950">பணியாளர் இன்சென்டிவ் விதிகள் & அறிக்கை</div>
                <div class="text-[10.5px] text-slate-600 mt-0.5">பணியாளர் புள்ளிகள் & மாத இன்சென்டிவ்</div>
              </button>
            </div>

            <!-- பிரிவு 1: கிளை நினைவூட்டல் கண்காணிப்பு அட்டவணை -->
            <div id="misReminderSectionBox" class="space-y-3 pt-2 border-t border-purple-100">
              <div class="flex flex-wrap justify-between items-center gap-2">
                <h3 class="text-xs font-black text-brand-violet uppercase">📞 கிளை வட்டி & கடன் நினைவூட்டல் கண்காணிப்பு</h3>
                <div class="flex items-center gap-2 text-xs">
                  <input type="date" id="mis_rem_date" value="${todayStr}" onchange="window.loadMisReminderMonitoring()" class="border-2 border-purple-200 px-3 py-1 rounded-xl bg-white font-bold text-brand-violet">
                  <button type="button" onclick="window.loadMisReminderMonitoring()" class="px-3 py-1 bg-purple-100 hover:bg-purple-200 text-brand-violet rounded-xl font-black cursor-pointer">புதுப்பி 🔄</button>
                </div>
              </div>

              <div class="grid grid-cols-2 sm:grid-cols-5 gap-2.5 text-xs">
                <div class="bg-purple-50 p-2.5 rounded-xl border border-purple-200">
                  <span class="text-purple-900 block font-bold text-[10px]">மொத்த முடிந்த சதவீதம்</span>
                  <b id="mis_tot_pct" class="text-base font-black text-brand-violet">0%</b>
                </div>
                <div class="bg-emerald-50 p-2.5 rounded-xl border border-emerald-200">
                  <span class="text-emerald-900 block font-bold text-[10px]">✅ வரச் சம்மதித்தவர்கள்</span>
                  <b id="mis_tot_promised" class="text-base font-black text-emerald-700">0</b>
                </div>
                <div class="bg-indigo-50 p-2.5 rounded-xl border border-indigo-200">
                  <span class="text-indigo-900 block font-bold text-[10px]">🔄 மாற்றச் சம்மதம்</span>
                  <b id="mis_tot_renewal" class="text-base font-black text-indigo-700">0</b>
                </div>
                <div class="bg-amber-50 p-2.5 rounded-xl border border-amber-200">
                  <span class="text-amber-900 block font-bold text-[10px]">📵 எடுக்காதவர்கள்</span>
                  <b id="mis_tot_noans" class="text-base font-black text-amber-700">0</b>
                </div>
                <div class="bg-rose-50 p-2.5 rounded-xl border border-rose-200">
                  <span class="text-rose-900 block font-bold text-[10px]">✉️ அனுப்பிய கடிதங்கள்</span>
                  <b id="mis_tot_letters" class="text-base font-black text-rose-600">0</b>
                </div>
              </div>

              <div class="overflow-x-auto border-2 border-purple-100 rounded-xl">
                <table class="w-full text-xs text-left">
                  <thead class="bg-purple-100 text-purple-950 border-b border-purple-200">
                    <tr>
                      <th class="p-2.5 font-bold">கிளை</th>
                      <th class="p-2.5 text-center font-bold">முடிந்தது / மொத்தம்</th>
                      <th class="p-2.5 text-center font-bold">முடிந்த %</th>
                      <th class="p-2.5 text-center font-bold">✅ வருவார்</th>
                      <th class="p-2.5 text-center font-bold">🔄 மாற்றுவார்</th>
                      <th class="p-2.5 text-center font-bold">📵 எடுக்கல</th>
                      <th class="p-2.5 text-center font-bold">✉️ கடிதம்</th>
                    </tr>
                  </thead>
                  <tbody id="misReminderTbody" class="divide-y divide-purple-50 text-slate-700">
                    <tr><td colspan="7" class="p-4 text-center text-slate-400 font-semibold">விவரங்கள் ஏற்றப்படுகின்றன...</td></tr>
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        `;

        if (refTab && refTab.parentElement) {
          refTab.parentElement.appendChild(misSec);
        } else {
          mainDash.appendChild(misSec);
        }
      }
    }

    // 2. MIS உள் பிரிவுகளைத் திறத்தல்
    window.openMisSubSection = function(key) {
      activeMisSubSection = key;
      const remBox = document.getElementById('misReminderSectionBox');

      if (key === 'REMINDER') {
        if (remBox) remBox.classList.remove('hidden');
        window.loadMisReminderMonitoring();
      } else if (key === 'PASSBOOK') {
        if (typeof window.openCompanyBankPassbookModal === 'function') {
          window.openCompanyBankPassbookModal();
        }
      } else if (key === '360') {
        if (typeof window.openMasterAudit360Modal === 'function') {
          window.openMasterAudit360Modal();
        }
      } else if (key === 'INCENTIVE') {
        if (typeof window.openIncentiveDashboardModal === 'function') {
          window.openIncentiveDashboardModal();
        }
      }
    };

    window.loadMisReminderMonitoring = async function() {
      buildMisMenuAndPage();
      const tbody = document.getElementById('misReminderTbody');
      if (!tbody) return;
      const dateVal = document.getElementById('mis_rem_date')?.value || document.getElementById('txn_date')?.value || new Date().toISOString().split('T')[0];

      try {
        const res = await fetch(`/api/hq/reminder-monitoring?date_str=${encodeURIComponent(dateVal)}&t=${Date.now()}`);
        const out = await res.json();
        if (!res.ok) return;

        const tot = out.totals || {};
        document.getElementById('mis_tot_pct').innerText = `${out.overall_pct ?? 0}%`;
        document.getElementById('mis_tot_promised').innerText = tot.promised_count ?? 0;
        document.getElementById('mis_tot_renewal').innerText = tot.renewal_count ?? 0;
        document.getElementById('mis_tot_noans').innerText = tot.no_answer_count ?? 0;
        document.getElementById('mis_tot_letters').innerText = tot.letter_sent_count ?? 0;

        const rows = out.branches || [];
        if (rows.length === 0) {
          tbody.innerHTML = `<tr><td colspan="7" class="p-4 text-center text-slate-400 font-semibold">கிளைத் தரவுகள் இல்லை</td></tr>`;
          return;
        }
        tbody.innerHTML = rows.map(r => {
          const pct = Number(r.completion_pct || 0);
          const pctColor = pct >= 80 ? 'text-emerald-700 bg-emerald-100' : (pct >= 40 ? 'text-amber-800 bg-amber-100' : 'text-rose-700 bg-rose-100');
          return `
            <tr class="hover:bg-purple-50/50">
              <td class="p-2.5 font-bold text-brand-violet">${r.branch_name} <span class="text-[10px] font-mono text-slate-500">(${r.branch_code})</span></td>
              <td class="p-2.5 text-center font-mono font-bold">${r.completed_count} / ${r.total_due}</td>
              <td class="p-2.5 text-center"><span class="px-2 py-0.5 rounded-lg font-black font-mono ${pctColor}">${pct}%</span></td>
              <td class="p-2.5 text-center font-mono font-black text-emerald-700">${r.promised_count}</td>
              <td class="p-2.5 text-center font-mono font-black text-indigo-700">${r.renewal_count}</td>
              <td class="p-2.5 text-center font-mono font-black text-amber-700">${r.no_answer_count}</td>
              <td class="p-2.5 text-center font-mono font-black text-rose-600">${r.letter_sent_count}</td>
            </tr>
          `;
        }).join('');
      } catch (e) {}
    };

    // 3. அனைத்து அனுமதிகளையும் (MIS + HQ Approval பிரிவுகள்) துல்லியமாகக் கட்டுப்படுத்துதல்
    function enforceAllUiPermissions() {
      const { u, isSuperAdmin, isBranchOnly, perms } = getLoggedUserPerms();
      if (!u) return;

      buildMisMenuAndPage();

      // A. MIS உரிமைகள் (4 வசதிகளில் ஏதேனும் ஒன்று இருந்தாலும் MIS மெனு தெரியும்)
      const allowMisReminder = isSuperAdmin || Boolean(perms.can_access_mis);
      const allowMisPassbook = isSuperAdmin || Boolean(perms.can_view_bank_passbook);
      const allowMis360 = isSuperAdmin || Boolean(perms.can_view_360_search);
      const allowMisIncentive = isSuperAdmin || Boolean(perms.can_access_mis || perms.can_manage_users);
      const showMainMisMenu = allowMisReminder || allowMisPassbook || allowMis360 || allowMisIncentive;

      const misBtn = document.getElementById('btn_misTab');
      if (misBtn) {
        misBtn.style.display = showMainMisMenu ? '' : 'none';
      }

      const cRem = document.getElementById('misCardBtn_REMINDER');
      const cPb = document.getElementById('misCardBtn_PASSBOOK');
      const c360 = document.getElementById('misCardBtn_360');
      const cInc = document.getElementById('misCardBtn_INCENTIVE');
      const remBox = document.getElementById('misReminderSectionBox');

      if (cRem) cRem.style.display = allowMisReminder ? '' : 'none';
      if (cPb) cPb.style.display = allowMisPassbook ? '' : 'none';
      if (c360) c360.style.display = allowMis360 ? '' : 'none';
      if (cInc) cInc.style.display = allowMisIncentive ? '' : 'none';
      if (remBox && !allowMisReminder) remBox.classList.add('hidden');

      // B. HQ Approval-ல் உள்ள 360° & Passbook பொத்தான்களை மறைத்தல் (இவை MIS மெனுவுக்குள் மாற்றப்பட்டுவிட்டன)
      const hqBtn360 = document.querySelector("#hqApprovalTab button[onclick*='openMasterAudit360Modal']");
      const hqBtnBank = document.querySelector("#hqApprovalTab button[onclick*='openCompanyBankPassbookModal']");
      if (hqBtn360) hqBtn360.style.display = 'none';
      if (hqBtnBank) hqBtnBank.style.display = 'none';

      // C. HQ Approval பிரிவுகளைத் தனித்தனி ID மூலம் பூட்டுதல்
      const hqRulesById = {
        hqLoanDeviationSection: isSuperAdmin || (!isBranchOnly && Boolean(perms.can_access_counter)),
        hqRebateSection: isSuperAdmin || Boolean(perms.can_approve_rebate),
        hqOtpExemptSection: isSuperAdmin || Boolean(perms.can_approve_otp_exempt),
        hqPacketOtpExemptSection: isSuperAdmin || Boolean(perms.can_approve_packet_otp_exempt || perms.can_approve_otp_exempt)
      };

      Object.entries(hqRulesById).forEach(([secId, isAllowed]) => {
        const el = document.getElementById(secId);
        if (el) {
          el.classList.toggle('hidden', !isAllowed);
          el.style.display = isAllowed ? '' : 'none';
        }
      });

      const tableParentRules = [
        { tbodyId: 'pendingPayoutsTableBody', allow: isSuperAdmin || Boolean(perms.can_manage_bank_transfers) },
        { tbodyId: 'pendingReceiptsTableBody', allow: isSuperAdmin || Boolean(perms.can_manage_bank_transfers) },
        { tbodyId: 'pendingVisitsTableBody', allow: isSuperAdmin || (!isBranchOnly && Boolean(perms.can_access_counter)) },
        { tbodyId: 'pendingKycTableBody', allow: isSuperAdmin || Boolean(perms.can_approve_kyc) },
        { tbodyId: 'pendingUpdatesTableBody', allow: isSuperAdmin || Boolean(perms.can_approve_updates) },
        { tbodyId: 'pendingExpensesTableBody', allow: isSuperAdmin || Boolean(perms.can_approve_expenses) },
        { tbodyId: 'pendingTreasuryTableBody', allow: isSuperAdmin || Boolean(perms.can_manage_treasury) },
        { tbodyId: 'hqGpStockTableBody', allow: isSuperAdmin || Boolean(perms.can_manage_gp_stock) },
        { tbodyId: 'pendingGssBenefitsTbody', allow: isSuperAdmin || Boolean(perms.can_approve_gss_benefit) },
        { tbodyId: 'pendingRdBenefitsTbody', allow: isSuperAdmin || Boolean(perms.can_approve_gss_benefit) },
        { tbodyId: 'pendingSiApprovalsTbody', allow: isSuperAdmin || Boolean(perms.can_approve_gss_benefit) }
      ];

      tableParentRules.forEach(rule => {
        const tbody = document.getElementById(rule.tbodyId);
        if (!tbody) return;
        const sectionBox = tbody.closest('div.space-y-2');
        if (sectionBox) {
          sectionBox.classList.toggle('hidden', !rule.allow);
          sectionBox.style.display = rule.allow ? '' : 'none';
        }
      });

      const btnPkt = document.getElementById('btnOpenHqPacketHub');
      if (btnPkt) {
        const allowPkt = isSuperAdmin || Boolean(perms.can_access_hq_packets || perms.can_approve_hq_packets);
        btnPkt.classList.toggle('hidden', !allowPkt);
        btnPkt.style.display = allowPkt ? '' : 'none';
      }

      const hasHqTabPerm = isSuperAdmin || Boolean(
        perms.can_approve_kyc ||
        perms.can_approve_updates ||
        perms.can_approve_otp_exempt ||
        perms.can_approve_packet_otp_exempt ||
        perms.can_approve_expenses ||
        perms.can_manage_treasury ||
        perms.can_manage_bank_transfers ||
        perms.can_approve_rebate ||
        perms.can_manage_gp_stock ||
        perms.can_approve_gss_benefit ||
        perms.can_access_hq_packets ||
        perms.can_approve_hq_packets ||
        (!isBranchOnly && perms.can_access_counter)
      );
      const hqNavBtn = document.getElementById('btn_hqApprovalTab');
      if (hqNavBtn) {
        hqNavBtn.style.display = hasHqTabPerm ? '' : 'none';
      }
    }

    // 4. switchTab உடன் misTab-ஐ முழுமையாக இணைத்தல்
    const origSwitchTab = window.switchTab;
    window.switchTab = function(tabId) {
      buildMisMenuAndPage();
      ['counterTab', 'hqApprovalTab', 'adminPanelTab', 'internalAuditTab', 'misTab'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.classList.add('hidden');
      });

      if (typeof origSwitchTab === 'function' && tabId !== 'misTab') {
        origSwitchTab.apply(this, arguments);
      }

      const target = document.getElementById(tabId);
      if (target) target.classList.remove('hidden');

      const navContainer = document.getElementById('navButtonsContainer');
      if (navContainer) {
        navContainer.querySelectorAll('button').forEach(btn => {
          btn.className = (btn.id === `btn_${tabId}`)
            ? 'px-3.5 py-1.5 text-xs font-black rounded-xl brand-gradient-gold-btn border border-yellow-400 shadow'
            : 'px-3.5 py-1.5 text-xs font-bold rounded-xl bg-purple-900 bg-opacity-40 text-purple-100 hover:bg-opacity-60 border border-purple-400';
        });
      }

      enforceAllUiPermissions();

      if (tabId === 'misTab') {
        const { isSuperAdmin, perms } = getLoggedUserPerms();
        if (isSuperAdmin || perms.can_access_mis) {
          window.openMisSubSection('REMINDER');
        }
      }
    };

    const origShowDash = window.showDashboard;
    if (typeof origShowDash === 'function') {
      window.showDashboard = function() {
        const res = origShowDash.apply(this, arguments);
        setTimeout(enforceAllUiPermissions, 80);
        return res;
      };
    }

    const origLoadHq = window.loadAllHqApprovals;
    if (typeof origLoadHq === 'function') {
      window.loadAllHqApprovals = async function() {
        const res = await origLoadHq.apply(this, arguments);
        setTimeout(enforceAllUiPermissions, 40);
        return res;
      };
    }

    setTimeout(enforceAllUiPermissions, 250);
    setTimeout(enforceAllUiPermissions, 1000);
  })();

// ===== Extracted from index.html (Lines 15994 - 16166) =====
  (function masterLoanSchemeController() {
    if (window._masterLoanSchemeControllerDone) return;
    window._masterLoanSchemeControllerDone = true;

    window.editScheme = function(id) {
      const s = (schemesCache || []).find(item => String(item.id) === String(id));
      if (!s) return alert("திட்ட விபரம் கிடைக்கவில்லை.");

      editingSchemeId = s.id;
      document.getElementById('sch_code').value = s.scheme_code || '';
      document.getElementById('sch_name').value = s.scheme_name || '';
      document.getElementById('sch_tenure').value = s.tenure_months || '';
      document.getElementById('sch_min_loan').value = s.min_loan_amount ?? 1000;
      document.getElementById('sch_max_loan').value = s.max_loan_amount ?? 1500000;
      document.getElementById('sch_min_days').value = s.min_interest_days ?? 7;
      document.getElementById('sch_ltv').value = s.max_ltv_percentage ?? 75;
      document.getElementById('sch_reminder_days').value = s.reminder_days ?? 30;
      document.getElementById('sch_auction_charge').value = s.auction_charge_amount ?? 500;
      document.getElementById('sch_proc_type').value = s.processing_charge_type || 'PLEDGE';

      document.getElementById('sch_pledge_calc').value = s.pledge_charge_calc || s.processing_charge_calc || 'AMOUNT';
      document.getElementById('sch_pledge_val').value = s.pledge_charge_value ?? s.processing_charge_value ?? 0;
      document.getElementById('sch_release_calc').value = s.release_charge_calc || s.processing_charge_calc || 'AMOUNT';
      document.getElementById('sch_release_val').value = s.release_charge_value ?? s.processing_charge_value ?? 0;

      // வட்டி அடுக்குகளை (Interest Slabs) நிரப்புதல்
      const slabsContainer = document.getElementById('slabsContainer');
      if (slabsContainer) {
        slabsContainer.innerHTML = '';
        let slabs = s.interest_slabs;
        if (typeof slabs === 'string') {
          try { slabs = JSON.parse(slabs); } catch (e) { slabs = []; }
        }
        if (!Array.isArray(slabs) || slabs.length === 0) {
          slabs = [{ from_days: 1, to_days: 30, rate_percent: 12 }];
        }

        slabs.forEach(sl => {
          const div = document.createElement('div');
          div.className = "grid grid-cols-3 gap-2 slab-row";
          div.innerHTML = `
            <input type="number" placeholder="From Day" value="${sl.from_days ?? ''}" class="border p-2 rounded-xl text-xs bg-white slab-from">
            <input type="number" placeholder="To Day" value="${sl.to_days ?? ''}" class="border p-2 rounded-xl text-xs bg-white slab-to">
            <input type="number" step="0.01" placeholder="வட்டி %" value="${sl.rate_percent ?? ''}" class="border p-2 rounded-xl text-xs bg-white slab-rate font-bold text-brand-violet">
          `;
          slabsContainer.appendChild(div);
        });
      }

      const titleEl = document.getElementById('schemeFormTitle');
      if (titleEl) titleEl.innerHTML = `<span>✏️</span> திட்டம் திருத்தம்: ${s.scheme_name} (${s.scheme_code})`;

      const submitBtn = document.getElementById('btnSubmitScheme');
      if (submitBtn) submitBtn.innerText = "💾 மாற்றங்களைச் சேமி (Update)";

      const cancelBtn = document.getElementById('btnCancelSchemeEdit');
      if (cancelBtn) cancelBtn.classList.remove('hidden');

      document.getElementById('sch_code')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    };

    window.resetSchemeForm = function() {
      editingSchemeId = null;
      document.getElementById('sch_code').value = '';
      document.getElementById('sch_name').value = '';
      document.getElementById('sch_tenure').value = '';
      document.getElementById('sch_min_loan').value = '1000';
      document.getElementById('sch_max_loan').value = '1500000';
      document.getElementById('sch_min_days').value = '7';
      document.getElementById('sch_ltv').value = '75';
      document.getElementById('sch_reminder_days').value = '30';
      document.getElementById('sch_auction_charge').value = '500';
      document.getElementById('sch_proc_type').value = 'PLEDGE';
      document.getElementById('sch_pledge_calc').value = 'AMOUNT';
      document.getElementById('sch_pledge_val').value = '100';
      document.getElementById('sch_release_calc').value = 'AMOUNT';
      document.getElementById('sch_release_val').value = '100';

      const slabsContainer = document.getElementById('slabsContainer');
      if (slabsContainer) {
        slabsContainer.innerHTML = `
          <div class="grid grid-cols-3 gap-2 slab-row">
            <input type="number" placeholder="From Day (1)" value="1" class="border p-2 rounded-xl text-xs bg-white slab-from">
            <input type="number" placeholder="To Day (30)" value="30" class="border p-2 rounded-xl text-xs bg-white slab-to">
            <input type="number" step="0.01" placeholder="வட்டி % (12)" value="12" class="border p-2 rounded-xl text-xs bg-white slab-rate font-bold text-brand-violet">
          </div>
          <div class="grid grid-cols-3 gap-2 slab-row">
            <input type="number" placeholder="From Day (31)" value="31" class="border p-2 rounded-xl text-xs bg-white slab-from">
            <input type="number" placeholder="To Day (90)" value="90" class="border p-2 rounded-xl text-xs bg-white slab-to">
            <input type="number" step="0.01" placeholder="வட்டி % (15)" value="15" class="border p-2 rounded-xl text-xs bg-white slab-rate font-bold text-brand-violet">
          </div>
        `;
      }

      const titleEl = document.getElementById('schemeFormTitle');
      if (titleEl) titleEl.innerHTML = `<span>📜</span> புதிய நகைக்கடன் திட்டம் உருவாக்கம் (New Loan Scheme)`;

      const submitBtn = document.getElementById('btnSubmitScheme');
      if (submitBtn) submitBtn.innerText = "+ திட்டத்தை உருவாக்கு";

      const cancelBtn = document.getElementById('btnCancelSchemeEdit');
      if (cancelBtn) cancelBtn.classList.add('hidden');
    };

    window.submitLoanSchemeForm = async function() {
      const code = document.getElementById('sch_code').value.trim();
      const name = document.getElementById('sch_name').value.trim();
      const tenure = parseInt(document.getElementById('sch_tenure').value);
      if (!code || !name || !tenure) return alert("திட்டக் குறியீடு, பெயர் மற்றும் கடன் காலம் தேவை.");

      const slabRows = document.querySelectorAll('#slabsContainer .slab-row');
      const slabs = [];
      slabRows.forEach(row => {
        const f = parseInt(row.querySelector('.slab-from').value);
        const t = parseInt(row.querySelector('.slab-to').value);
        const r = parseFloat(row.querySelector('.slab-rate').value);
        if (!isNaN(f) && !isNaN(t) && !isNaN(r)) {
          slabs.push({ from_days: f, to_days: t, rate_percent: r });
        }
      });

      if (slabs.length === 0) return alert("குறைந்தது ஒரு வட்டி அடுக்காவது அமைக்கவும்.");

      const pCalc = document.getElementById('sch_pledge_calc').value || 'AMOUNT';
      const pVal = parseFloat(document.getElementById('sch_pledge_val').value) || 0;
      const rCalc = document.getElementById('sch_release_calc').value || 'AMOUNT';
      const rVal = parseFloat(document.getElementById('sch_release_val').value) || 0;

      const payload = {
        scheme_code: code,
        scheme_name: name,
        tenure_months: tenure,
        min_loan_amount: parseFloat(document.getElementById('sch_min_loan').value) || 1000,
        max_loan_amount: parseFloat(document.getElementById('sch_max_loan').value) || 1500000,
        min_interest_days: parseInt(document.getElementById('sch_min_days').value) || 7,
        max_ltv_percentage: parseFloat(document.getElementById('sch_ltv').value) || 75,
        reminder_days: parseInt(document.getElementById('sch_reminder_days').value) || 30,
        auction_grace_days: 30,
        auction_charge_amount: parseFloat(document.getElementById('sch_auction_charge').value) || 500,
        processing_charge_type: document.getElementById('sch_proc_type').value,
        processing_charge_calc: pCalc,
        processing_charge_value: pVal,
        pledge_charge_calc: pCalc,
        pledge_charge_value: pVal,
        release_charge_calc: rCalc,
        release_charge_value: rVal,
        interest_slabs: slabs,
        purity_rate_multipliers: { "916": 0.75, "22CT": 0.75, "18CT": 0.60, "999": 0.85 }
      };

      const url = editingSchemeId
        ? `/api/admin/scheme/${editingSchemeId}`
        : '/api/admin/scheme/create';
      const method = editingSchemeId ? 'PUT' : 'POST';

      const res = await fetch(url, {
        method: method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (res.ok) {
        alert("✅ " + data.message);
        window.resetSchemeForm();
        loadSchemesList();
        loadSchemesDropdown();
      } else {
        alert("❌ பிழை: " + (data.detail || "சேமிக்க முடியவில்லை"));
      }
    };
  })();

// ===== Extracted from index.html (Lines 16167 - 16222) =====
  // அடகு வைக்கும்போது (Pledge) மற்றும் திருப்பும்போது (Release) தனித்தனி Processing கட்டணம் கணக்கிடுதல்
  (function applyPledgeAndReleaseCharges() {
    window.recalculatePledgeCharge = function() {
      const chargesInput = document.getElementById('charges_amount');
      const loanInput = document.getElementById('loan_amount');
      if (!chargesInput || !loanInput || !currentSelectedScheme || isDraftLocked) return;

      const currentLoanAmt = parseFloat(loanInput.value) || 0;
      const pType = currentSelectedScheme.processing_charge_type;

      if (pType === 'PLEDGE' || pType === 'BOTH') {
        const calcMode = currentSelectedScheme.pledge_charge_calc || currentSelectedScheme.processing_charge_calc || 'AMOUNT';
        const calcVal = parseFloat(currentSelectedScheme.pledge_charge_value ?? currentSelectedScheme.processing_charge_value ?? 0);

        if (currentLoanAmt <= 0) {
          chargesInput.value = 0;
        } else if (calcMode === 'AMOUNT') {
          chargesInput.value = calcVal;
        } else {
          chargesInput.value = Math.round((currentLoanAmt * calcVal) / 100);
        }
      } else {
        chargesInput.value = 0;
      }
    };

    const origOpenRepay = window.openLoanRepaymentModal;
    if (typeof origOpenRepay === 'function') {
      window.openLoanRepaymentModal = function(loanId, actionType) {
        origOpenRepay.apply(this, arguments);
        if (!currentRepayLoanObj) return;

        const loan = currentRepayLoanObj;
        const schemeObj = (schemesCache || []).find(s => s.scheme_name === loan.scheme_name);
        if (!schemeObj) return;

        const pType = schemeObj.processing_charge_type;
        const principal = parseFloat(loan.outstanding_principal ?? loan.loan_amount ?? 0);

        let otherChg = 0;
        if (pType === 'RELEASE' || pType === 'BOTH') {
          const rMode = schemeObj.release_charge_calc || schemeObj.processing_charge_calc || 'AMOUNT';
          const rVal = parseFloat(schemeObj.release_charge_value ?? schemeObj.processing_charge_value ?? 0);
          otherChg = (rMode === 'AMOUNT') ? rVal : Math.round((principal * rVal) / 100);
        }

        currentRepayLoanObj._otherChg = otherChg;
        if (typeof switchRepaymentTab === 'function') {
          const curTab = document.getElementById('rep_action_type')?.value || actionType || 'INTEREST';
          switchRepaymentTab(curTab);
        }
      };
    }
  })();

// ===== Extracted from index.html (Lines 16223 - 16303) =====
  (function forceShowAdminTabAndLoadMenus() {
    if (window._forceShowAdminTabReady) return;
    window._forceShowAdminTabReady = true;

    function openAdminTabCleanly() {
      ['counterTab', 'hqApprovalTab', 'internalAuditTab', 'misTab'].forEach(id => {
        const el = document.getElementById(id);
        if (el) {
          el.classList.add('hidden');
          el.style.setProperty('display', 'none', 'important');
        }
      });

      const adminTab = document.getElementById('adminPanelTab');
      if (adminTab) {
        adminTab.classList.remove('hidden');
        adminTab.style.setProperty('display', 'block', 'important');
        adminTab.style.setProperty('visibility', 'visible', 'important');
        adminTab.style.setProperty('opacity', '1', 'important');
      }

      const navContainer = document.getElementById('navButtonsContainer');
      if (navContainer) {
        navContainer.querySelectorAll('button').forEach(btn => {
          const isAdminBtn = btn.id === 'btn_adminPanelTab' || (btn.textContent || '').includes('Admin') || (btn.textContent || '').includes('நிர்வாகம்');
          btn.className = isAdminBtn
            ? 'px-3.5 py-1.5 text-xs font-black rounded-xl brand-gradient-gold-btn border border-yellow-400 shadow'
            : 'px-3.5 py-1.5 text-xs font-bold rounded-xl bg-purple-900 bg-opacity-40 text-purple-100 hover:bg-opacity-60 border border-purple-400';
        });
      }

      if (typeof fetchAndSetupPurityDropdown === 'function') fetchAndSetupPurityDropdown();
      if (typeof loadSchemesList === 'function') loadSchemesList();
      if (typeof loadCompanyBanksList === 'function') loadCompanyBanksList();
      if (typeof loadAdminBankLockers === 'function') loadAdminBankLockers();
      if (typeof loadBranchesList === 'function') loadBranchesList();
      if (typeof loadStaffList === 'function') loadStaffList();
      if (typeof loadAuditDocRulesAdmin === 'function') loadAuditDocRulesAdmin();
      if (typeof loadGssSchemesList === 'function') loadGssSchemesList();
      if (typeof loadRdSchemesList === 'function') loadRdSchemesList();
      if (typeof loadSiSchemesList === 'function') loadSiSchemesList();
    }

    const prevSwitchTab = window.switchTab;
    window.switchTab = function(tabId) {
      if (tabId === 'adminPanelTab') {
        window._isOnAdminTab = true;
        openAdminTabCleanly();
        return;
      }
      window._isOnAdminTab = false;
      const adminTab = document.getElementById('adminPanelTab');
      if (adminTab) adminTab.style.setProperty('display', 'none', 'important');
      if (typeof prevSwitchTab === 'function') {
        return prevSwitchTab.apply(this, arguments);
      }
    };

    document.addEventListener('click', function(e) {
      const btn = e.target.closest('button');
      if (!btn) return;
      const txt = (btn.textContent || '').trim();
      if (btn.id === 'btn_adminPanelTab' || txt.includes('Admin') || txt.includes('நிர்வாகம்')) {
        window._isOnAdminTab = true;
        setTimeout(openAdminTabCleanly, 30);
      } else if (btn.id !== 'btn_misTab' && !txt.includes('MIS')) {
        window._isOnAdminTab = false;
      }
    }, true);

    setInterval(() => {
      if (window._isOnAdminTab) {
        const adminTab = document.getElementById('adminPanelTab');
        if (adminTab && (adminTab.classList.contains('hidden') || getComputedStyle(adminTab).display === 'none')) {
          openAdminTabCleanly();
        }
      }
    }, 500);
  })();

// ===== Extracted from index.html (Lines 16304 - 16390) =====
  (function finalCleanMenuAndSchemeController() {
    if (window._finalCleanMenuControllerReady) return;
    window._finalCleanMenuControllerReady = true;

    // 1. அடகு வைக்கும்போது (Pledge) & திருப்பும்போது (Release) தனித்தனி கட்டணம்
    window.recalculatePledgeCharge = function() {
      const chargesInput = document.getElementById('charges_amount');
      const loanInput = document.getElementById('loan_amount');
      if (!chargesInput || !loanInput || !currentSelectedScheme || isDraftLocked) return;

      const currentLoanAmt = parseFloat(loanInput.value) || 0;
      const pType = currentSelectedScheme.processing_charge_type;

      if (pType === 'PLEDGE' || pType === 'BOTH') {
        const calcMode = currentSelectedScheme.pledge_charge_calc || currentSelectedScheme.processing_charge_calc || 'AMOUNT';
        const calcVal = parseFloat(currentSelectedScheme.pledge_charge_value ?? currentSelectedScheme.processing_charge_value ?? 0);

        if (currentLoanAmt <= 0) {
          chargesInput.value = 0;
        } else if (calcMode === 'AMOUNT') {
          chargesInput.value = calcVal;
        } else {
          chargesInput.value = Math.round((currentLoanAmt * calcVal) / 100);
        }
      } else {
        chargesInput.value = 0;
      }
    };

    // 2. அனைத்து மேல் மெனு டேப்களையும் சீராகத் திறத்தல்
    const ALL_TABS = ['counterTab', 'hqApprovalTab', 'adminPanelTab', 'internalAuditTab', 'misTab'];

    function highlightNavButton(activeTabId) {
      const navBox = document.getElementById('navButtonsContainer');
      if (!navBox) return;
      navBox.querySelectorAll('button').forEach(btn => {
        const matched =
          btn.id === `btn_${activeTabId}` ||
          (activeTabId === 'misTab' && (btn.id === 'btn_misTab' || btn.id === 'navMisBtn')) ||
          (activeTabId === 'adminPanelTab' && (btn.id === 'btn_adminPanelTab' || (btn.textContent || '').includes('Admin') || (btn.textContent || '').includes('நிர்வாகம்')));

        btn.className = matched
          ? 'px-3.5 py-1.5 text-xs font-black rounded-xl brand-gradient-gold-btn border border-yellow-400 shadow cursor-pointer'
          : 'px-3.5 py-1.5 text-xs font-bold rounded-xl bg-purple-900 bg-opacity-40 text-purple-100 hover:bg-opacity-60 border border-purple-400 cursor-pointer';
      });
    }

    window.switchTab = function(tabId) {
      ALL_TABS.forEach(id => {
        const el = document.getElementById(id);
        if (!el) return;
        if (id === tabId) {
          el.classList.remove('hidden');
          el.style.setProperty('display', 'block', 'important');
        } else {
          el.classList.add('hidden');
          el.style.setProperty('display', 'none', 'important');
        }
      });

      highlightNavButton(tabId);

      if (tabId === 'counterTab') {
        if (typeof checkCurrentDateStatus === 'function') checkCurrentDateStatus();
        if (typeof renderHeldDraftsBar === 'function') renderHeldDraftsBar();
      } else if (tabId === 'hqApprovalTab') {
        if (typeof loadAllHqApprovals === 'function') loadAllHqApprovals();
      } else if (tabId === 'internalAuditTab') {
        if (typeof loadInternalAuditorDashboard === 'function') loadInternalAuditorDashboard(1);
      } else if (tabId === 'adminPanelTab') {
        if (typeof fetchAndSetupPurityDropdown === 'function') fetchAndSetupPurityDropdown();
        if (typeof loadSchemesList === 'function') loadSchemesList();
        if (typeof loadCompanyBanksList === 'function') loadCompanyBanksList();
        if (typeof loadAdminBankLockers === 'function') loadAdminBankLockers();
        if (typeof loadBranchesList === 'function') loadBranchesList();
        if (typeof loadStaffList === 'function') loadStaffList();
        if (typeof loadAuditDocRulesAdmin === 'function') loadAuditDocRulesAdmin();
        if (typeof loadGssSchemesList === 'function') loadGssSchemesList();
        if (typeof loadRdSchemesList === 'function') loadRdSchemesList();
        if (typeof loadSiSchemesList === 'function') loadSiSchemesList();
      } else if (tabId === 'misTab') {
        if (typeof window.openMisSubSection === 'function') window.openMisSubSection('REMINDER');
      }
    };
  })();

// ===== Extracted from index.html (Lines 16392 - 17506) =====
  (function initEnterpriseBullionHubV2() {
    if (window._enterpriseBullionHubV2Ready) return;
    window._enterpriseBullionHubV2Ready = true;

    let hbVendorsCache = [];
    let hbNewOrnamentsDraft = [];

    function getBullionPerms() {
      const u = window.currentUser || JSON.parse(localStorage.getItem('gold_app_user') || 'null');
      const p = u?.permissions || {};
      const legacyAll = Boolean(p.can_manage_bullion === true);
      const melt = Boolean(p.can_bullion_melt === true || legacyAll);
      const refine = Boolean(p.can_bullion_refine === true || legacyAll);
      const vendor = Boolean(p.can_bullion_vendor === true || legacyAll);
      const stock = Boolean(p.can_bullion_stock === true || legacyAll);
      const dash = Boolean(p.can_view_bullion_dashboard === true || melt || refine || vendor || stock);
      return { u, dash, melt, refine, vendor, stock };
    }

    function buildBullionTopTabAndPage() {
      const mainDash = document.getElementById('mainDashboard');
      const navBox = document.getElementById('navButtonsContainer');
      if (!mainDash || !navBox) return;

      const bp = getBullionPerms();

      // 1. மேல் மெனு பட்டையில் '🏆 Bullion Hub' டேப் பொத்தான்
      let navBtn = document.getElementById('btn_bullionHubTab');
      if (!bp.dash) {
        if (navBtn) navBtn.remove();
        const existingPage = document.getElementById('bullionHubTab');
        if (existingPage) existingPage.classList.add('hidden');
        return;
      }

      if (!navBtn) {
        navBtn = document.createElement('button');
        navBtn.type = 'button';
        navBtn.id = 'btn_bullionHubTab';
        navBtn.innerHTML = '🏆 Bullion Hub';
        navBtn.className = 'px-3.5 py-1.5 text-xs font-bold rounded-xl bg-purple-900 bg-opacity-40 text-purple-100 hover:bg-opacity-60 border border-purple-400 cursor-pointer';
        navBtn.onclick = () => window.switchTab('bullionHubTab');
        navBox.appendChild(navBtn);
      }

      // 2. பிரதான டேப் திரை (#bullionHubTab)
      if (!document.getElementById('bullionHubTab')) {
        const sec = document.createElement('div');
        sec.id = 'bullionHubTab';
        sec.className = 'hidden space-y-5';
        sec.innerHTML = `
          <div class="bg-white p-5 rounded-3xl shadow-sm border-2 border-brand-gold space-y-4">
            <div class="flex flex-wrap justify-between items-center gap-2 border-b border-purple-100 pb-3">
              <div>
                <h2 class="text-base font-extrabold text-brand-violet">🏆 HQ Bullion, உருக்குதல், சுத்திகரிப்பு & வியாபாரி கணக்கு மையம்</h2>
                <p class="text-[11px] text-slate-500">பழைய நகை & Testing கட்டி உருக்குதல் ➔ 100% சுத்திகரிப்பு ➔ வியாபாரி விற்பனை / முன்பணம் கழித்தல் ➔ விற்பனை சரக்கு இருப்பு</p>
              </div>
              <button type="button" onclick="window.loadHqBullionHubData()" class="px-4 py-1.5 bg-purple-100 hover:bg-purple-200 text-brand-violet rounded-xl text-xs font-black cursor-pointer">🔄 இருப்பு புதுப்பி</button>
            </div>

            <!-- 5 நேரடித் தங்க இருப்பு அட்டைகள் -->
            <div class="grid grid-cols-2 sm:grid-cols-5 gap-2.5 text-xs">
              <div class="p-3 rounded-2xl bg-amber-50 border-2 border-amber-300">
                <span class="text-amber-900 block font-bold text-[10.5px]">1. உருக்காத பழைய நகை (HQ):</span>
                <b id="hb_stat_raw" class="text-base font-black text-amber-950 font-mono">0.000 g</b>
                <span id="hb_stat_raw_cnt" class="block text-[10px] text-slate-600">0 நகைகள் | Testing Bit: 0.000g</span>
              </div>
              <div class="p-3 rounded-2xl bg-purple-50 border-2 border-purple-300">
                <span class="text-purple-900 block font-bold text-[10.5px]">2. வியாபார கட்டி இருப்பு:</span>
                <b id="hb_stat_melted" class="text-base font-black text-brand-violet font-mono">0.000 g</b>
                <span id="hb_stat_melted_fine" class="block text-[10px] text-purple-800 font-bold">Fine (100%): 0.000 g</span>
              </div>
              <div class="p-3 rounded-2xl bg-emerald-50 border-2 border-emerald-300">
                <span class="text-emerald-900 block font-bold text-[10.5px]">3. சுத்திகரித்த 100% தங்கம்:</span>
                <b id="hb_stat_pure" class="text-base font-black text-emerald-700 font-mono">0.000 g</b>
                <span class="block text-[10px] text-slate-600">ஆசாரிக்கு வழங்கத் தயார்</span>
              </div>
              <div class="p-3 rounded-2xl bg-indigo-50 border-2 border-indigo-300">
                <span class="text-indigo-900 block font-bold text-[10.5px]">4. HQ விற்பனை நகை இருப்பு:</span>
                <b id="hb_stat_hq_retail" class="text-base font-black text-indigo-900 font-mono">0.000 g</b>
                <span class="block text-[10px] text-slate-600">கிளைக்கு ஒதுக்கத் தயார்</span>
              </div>
              <div class="p-3 rounded-2xl bg-teal-50 border-2 border-teal-300">
                <span class="text-teal-900 block font-bold text-[10.5px]">5. கிளைகளில் விற்பனை இருப்பு:</span>
                <b id="hb_stat_br_retail" class="text-base font-black text-teal-800 font-mono">0.000 g</b>
                <span class="block text-[10px] text-slate-600">கிளை கவுண்ட்டரில் உள்ளது</span>
              </div>
            </div>

            <!-- 4 உள் டேப்கள் (அனுமதி உள்ளவை மட்டும் தெரியும்) -->
            <div id="hbInnerTabsBar" class="flex flex-wrap gap-2 border-b border-slate-200 pb-2 text-xs">
              <button type="button" id="hbTabBtn_MELT" onclick="window.switchHqBullionTab('MELT')" class="px-4 py-2 rounded-xl font-black cursor-pointer">🔥 1. உருக்குதல் (Melting)</button>
              <button type="button" id="hbTabBtn_REFINE" onclick="window.switchHqBullionTab('REFINE')" class="px-4 py-2 rounded-xl font-bold cursor-pointer">✨ 2. 100% சுத்திகரிப்பு (Refining)</button>
              <button type="button" id="hbTabBtn_VENDOR" onclick="window.switchHqBullionTab('VENDOR')" class="px-4 py-2 rounded-xl font-bold cursor-pointer">🤝 3. வியாபாரிகள் & ஆசாரிகள் கணக்கு</button>
              <button type="button" id="hbTabBtn_STOCK" onclick="window.switchHqBullionTab('STOCK')" class="px-4 py-2 rounded-xl font-bold cursor-pointer">💍 4. புதிய நகை விற்பனை இருப்பு</button>
            </div>

            <!-- ==================== டேப் 1: உருக்குதல் (MELTING + QUICK ADVANCE) ==================== -->
            <div id="hbSec_MELT" class="hidden space-y-4 text-xs">
              <!-- உருக்கும்போதே வியாபாரியிடம் முன்பணம் வாங்கும் விரைவுப் பெட்டி -->
              <div class="bg-purple-50/80 p-3.5 rounded-2xl border-2 border-purple-300 space-y-2">
                <div class="font-black text-brand-violet">📥 விரைவு வியாபாரி முன்பணம் பெறுதல் (Quick Advance during Melting):</div>
                <div class="grid grid-cols-1 sm:grid-cols-5 gap-2">
                  <select id="hb_qadv_vendor" class="border-2 border-purple-200 p-2 rounded-xl bg-white font-bold text-brand-violet"></select>
                  <input type="number" step="0.01" id="hb_qadv_amt" placeholder="முன்பணத் தொகை (₹) *" class="border-2 border-purple-200 p-2 rounded-xl bg-white font-black text-emerald-700">
                  <select id="hb_qadv_mode" onchange="document.getElementById('hb_qadv_bank_wrap').classList.toggle('hidden', this.value!=='BANK')" class="border border-purple-200 p-2 rounded-xl bg-white font-bold">
                    <option value="CASH">💵 ரொக்கம் (HQ Cash)</option>
                    <option value="BANK">🏦 வங்கி (Company Bank)</option>
                  </select>
                  <div id="hb_qadv_bank_wrap" class="hidden flex gap-1">
                    <select id="hb_qadv_bank_id" class="w-1/2 border p-2 rounded-xl bg-white text-[11px] font-bold"></select>
                    <input type="text" id="hb_qadv_ref" placeholder="UTR" class="w-1/2 border p-2 rounded-xl bg-white font-mono text-[11px]">
                  </div>
                  <button type="button" onclick="submitQuickMeltingAdvance()" style="background-color:#723a91;color:#fff;" class="py-2 px-3 rounded-xl font-black shadow cursor-pointer">💾 முன்பணம் பதி</button>
                </div>
              </div>

              <!-- புதிய உருக்குதல் பதிவு -->
              <div class="bg-amber-50/80 p-4 rounded-2xl border-2 border-amber-400 space-y-3">
                <div class="font-black text-amber-950 text-sm">🔥 புதிய உருக்குதல் பதிவு (New Melting Batch — Testing கட்டி & வியாபார கட்டி)</div>
                <div class="grid grid-cols-1 sm:grid-cols-6 gap-2.5">
                  <div>
                    <label class="block font-bold text-slate-700 mb-1">மொத்த உள்ளீட்டு எடை:</label>
                    <input type="text" id="hb_melt_in_wt" readonly value="0.000 g" class="w-full border border-amber-300 p-2 rounded-xl bg-amber-100 font-mono font-black text-amber-950">
                  </div>
                  <div>
                    <label class="block font-bold text-purple-900 mb-1">1. டெஸ்டிங் கட்டி எடை (g) *</label>
                    <input type="number" step="0.001" id="hb_melt_test_wt" oninput="calcMeltingPreview()" value="0" placeholder="எ.கா: 1.500" class="w-full border-2 border-purple-400 p-2 rounded-xl bg-white font-mono font-black text-brand-violet">
                  </div>
                  <div>
                    <label class="block font-bold text-emerald-900 mb-1">2. வியாபார கட்டி எடை (g) *</label>
                    <input type="number" step="0.001" id="hb_melt_trade_wt" oninput="calcMeltingPreview()" placeholder="எ.கா: 102.300" class="w-full border-2 border-emerald-500 p-2 rounded-xl bg-white font-mono font-black text-emerald-800">
                  </div>
                  <div>
                    <label class="block font-bold text-slate-700 mb-1">சராசரி தரம் % (விருப்பம்):</label>
                    <input type="number" step="0.01" id="hb_melt_purity" oninput="calcMeltingPreview()" placeholder="பின்னர் பதியலாம்" class="w-full border border-amber-300 p-2 rounded-xl bg-white font-mono font-bold">
                  </div>
                  <div>
                    <label class="block font-bold text-slate-700 mb-1">உருக்குக் கழிவு & Fine:</label>
                    <div id="hb_melt_preview" class="p-2 rounded-xl bg-white border border-amber-200 font-mono font-bold text-[11px] text-rose-700">கழிவு: 0.000g</div>
                  </div>
                  <div class="flex items-end">
                    <button type="button" onclick="submitGoldMeltingBatch()" style="background-color:#d97706;color:#fff;" class="w-full py-2.5 px-3 rounded-xl font-black shadow cursor-pointer">🔥 உருக்கிப் பதி</button>
                  </div>
                </div>
                <input type="text" id="hb_melt_remarks" placeholder="குறிப்புகள் (விரும்பினால்)..." class="w-full border border-amber-200 p-2 rounded-xl bg-white">

                <!-- உள்ளீடு A: HQ பழைய நகைகள் -->
                <div class="font-bold text-slate-800 pt-1">A. உருக்க வேண்டிய HQ பழைய நகைகளைத் தேர்வு செய்க:</div>
                <div class="overflow-x-auto border border-amber-200 rounded-xl bg-white max-h-44 overflow-y-auto">
                  <table class="w-full text-left text-xs">
                    <thead class="bg-amber-100 text-amber-950 sticky top-0">
                      <tr>
                        <th class="p-2 text-center"><input type="checkbox" onclick="toggleAllMeltItems(this.checked)"></th>
                        <th class="p-2">டேக் எண்</th>
                        <th class="p-2">நகை விவரம்</th>
                        <th class="p-2">தரம்</th>
                        <th class="p-2 text-right">நிகர எடை (g)</th>
                      </tr>
                    </thead>
                    <tbody id="hbRawMeltItemsTbody" class="divide-y divide-amber-100"></tbody>
                  </table>
                </div>

                <!-- உள்ளீடு B: முந்தைய பேட்ச்களின் டெஸ்டிங் கட்டிகள் (Testing Bits) -->
                <div class="font-bold text-purple-950 pt-1">B. முந்தைய பேட்ச்களின் டெஸ்டிங் கட்டிகள் (அடுத்த உருக்குதலில் சேர்க்க வேண்டியவை):</div>
                <div class="overflow-x-auto border-2 border-purple-200 rounded-xl bg-white max-h-40 overflow-y-auto">
                  <table class="w-full text-left text-xs">
                    <thead class="bg-purple-100 text-brand-violet sticky top-0">
                      <tr>
                        <th class="p-2 text-center">தேர்வு</th>
                        <th class="p-2">Batch எண்</th>
                        <th class="p-2">உருக்கிய தேதி</th>
                        <th class="p-2 text-center">டெஸ்டிங் பியூரிட்டி %</th>
                        <th class="p-2 text-right">டெஸ்டிங் கட்டி எடை (g)</th>
                      </tr>
                    </thead>
                    <tbody id="hbTestingBitsTbody" class="divide-y divide-purple-100"></tbody>
                  </table>
                </div>
              </div>

              <!-- உருக்கிய பேட்ச்கள் பட்டியல் + விரைவு Touch % பதிவு -->
              <div class="overflow-x-auto border-2 border-purple-100 rounded-2xl">
                <table class="w-full text-left text-xs">
                  <thead class="bg-purple-100 text-brand-violet">
                    <tr>
                      <th class="p-2.5">Batch No & தேதி</th>
                      <th class="p-2.5 text-right">உள்ளீடு (g)</th>
                      <th class="p-2.5 text-right">Testing கட்டி (g)</th>
                      <th class="p-2.5 text-right">வியாபார கட்டி (g)</th>
                      <th class="p-2.5 text-right">கழிவு (Loss)</th>
                      <th class="p-2.5 text-center">Testing Purity %</th>
                      <th class="p-2.5 text-right">Fine 100% (g)</th>
                      <th class="p-2.5 text-center">நிலை</th>
                    </tr>
                  </thead>
                  <tbody id="hbMeltedBatchesTbody" class="divide-y divide-purple-100"></tbody>
                </table>
              </div>
            </div>

            <!-- ==================== டேப் 2: 100% சுத்திகரிப்பு (REFINING) ==================== -->
            <div id="hbSec_REFINE" class="hidden space-y-4 text-xs">
              <div class="bg-emerald-50/70 p-4 rounded-2xl border-2 border-emerald-300 space-y-3">
                <div class="font-black text-emerald-950 text-sm">✨ வியாபார கட்டியை 100% தூய தங்கமாக மாற்றுதல் (Refining to 100% Pure Gold)</div>
                <div class="grid grid-cols-1 sm:grid-cols-4 gap-3">
                  <div>
                    <label class="block font-bold text-slate-700 mb-1">சுத்திகரிப்புக்குப் பின் 100% எடை (g) *</label>
                    <input type="number" step="0.001" id="hb_ref_pure_wt" placeholder="எ.கா: 94.850" class="w-full border-2 border-emerald-400 p-2 rounded-xl bg-white font-mono font-black text-emerald-800">
                  </div>
                  <div>
                    <label class="block font-bold text-slate-700 mb-1">சுத்திகரிப்புச் செலவு (₹)</label>
                    <input type="number" step="0.01" id="hb_ref_chg" value="0" class="w-full border border-emerald-300 p-2 rounded-xl bg-white font-bold">
                  </div>
                  <div>
                    <label class="block font-bold text-slate-700 mb-1">குறிப்பு (Refiner / Lab):</label>
                    <input type="text" id="hb_ref_remarks" placeholder="குறிப்பு..." class="w-full border border-emerald-300 p-2 rounded-xl bg-white">
                  </div>
                  <div class="flex items-end">
                    <button type="button" onclick="submitGoldRefiningBatch()" style="background-color:#059669;color:#fff;" class="w-full py-2.5 px-3 rounded-xl font-black shadow cursor-pointer">✨ 100% தங்கமாகப் பதி</button>
                  </div>
                </div>
                <div class="font-bold text-slate-700">சுத்திகரிக்க வேண்டிய வியாபார கட்டி Batch-களைத் தேர்வு செய்க:</div>
                <div id="hbRefineSelectList" class="grid grid-cols-1 sm:grid-cols-3 gap-2"></div>
              </div>

              <div class="overflow-x-auto border-2 border-emerald-100 rounded-2xl">
                <table class="w-full text-left text-xs">
                  <thead class="bg-emerald-100 text-emerald-950">
                    <tr>
                      <th class="p-2.5">Refine No</th>
                      <th class="p-2.5">தேதி</th>
                      <th class="p-2.5 text-right">உள்ளீட்டு வியாபார கட்டி (g)</th>
                      <th class="p-2.5 text-right">கிடைத்த 100% எடை (g)</th>
                      <th class="p-2.5 text-right">கழிவு (g)</th>
                      <th class="p-2.5 text-center">நிலை</th>
                    </tr>
                  </thead>
                  <tbody id="hbRefinedBatchesTbody" class="divide-y divide-emerald-100"></tbody>
                </table>
              </div>
            </div>

            <!-- ==================== டேப் 3: வியாபாரிகள் & ஆசாரிகள் கணக்கு ==================== -->
            <div id="hbSec_VENDOR" class="hidden space-y-4 text-xs">
              <div class="bg-purple-50/70 p-3.5 rounded-2xl border border-purple-200 space-y-2">
                <div class="font-black text-brand-violet">➕ புதிய வியாபாரி / ஆசாரி கணக்கு தொடங்குதல்:</div>
                <div class="grid grid-cols-1 sm:grid-cols-5 gap-2">
                  <input type="text" id="hb_vnd_name" placeholder="வியாபாரி / ஆசாரி பெயர் *" class="border p-2 rounded-xl bg-white font-bold">
                  <select id="hb_vnd_type" class="border p-2 rounded-xl bg-white font-bold text-brand-violet">
                    <option value="BOTH">இரண்டும் (Bullion & Goldsmith)</option>
                    <option value="BULLION_BUYER">தங்கம் வாங்குபவர் (Bullion Buyer)</option>
                    <option value="GOLDSMITH">நகை செய்பவர் (Goldsmith / Vendor)</option>
                  </select>
                  <input type="tel" id="hb_vnd_mobile" placeholder="மொபைல் எண்" class="border p-2 rounded-xl bg-white">
                  <input type="text" id="hb_vnd_gst" placeholder="GST / முகவரி" class="border p-2 rounded-xl bg-white">
                  <button type="button" onclick="createBullionVendorAdmin()" style="background-color:#723a91;color:#fff;" class="py-2 px-3 rounded-xl font-black shadow cursor-pointer">+ வியாபாரி சேர்</button>
                </div>
              </div>

              <div class="bg-amber-50/80 p-4 rounded-2xl border-2 border-amber-400 space-y-3">
                <div class="font-black text-amber-950 text-sm">🤝 வியாபாரி / ஆசாரி பரிவர்த்தனைப் பதிவு</div>
                <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <div>
                    <label class="block font-bold text-slate-700 mb-1">1. வியாபாரி / ஆசாரி தேர்வு *</label>
                    <select id="hb_txn_vendor_id" onchange="window.onBullionVendorSelected()" class="w-full border-2 border-amber-300 p-2 rounded-xl bg-white font-bold text-brand-violet"></select>
                  </div>
                  <div>
                    <label class="block font-bold text-slate-700 mb-1">2. நடவடிக்கை வகை *</label>
                    <select id="hb_txn_type" onchange="window.toggleBullionTxnFields()" class="w-full border-2 border-amber-300 p-2 rounded-xl bg-white font-bold text-amber-950">
                      <option value="ADVANCE_RECEIVED">📥 வியாபாரியிடம் முன்பணம் பெறுதல் (Advance Received)</option>
                      <option value="MELTED_GOLD_SALE">🔥 வியாபார கட்டி விற்பனை (Testing Purity + முன்பணம் கழிவு)</option>
                      <option value="PURE_GOLD_ISSUED">✨ 100% தூய தங்கத்தை ஆசாரியிடம் கொடுத்தல் (Gold Issue)</option>
                      <option value="ORNAMENT_PURCHASE_GOLD">💍 கொடுத்த தங்கத்திற்குப் புதிய நகை வாங்குதல் + செய்கூலி</option>
                      <option value="ORNAMENT_PURCHASE_CASH">💵 பணம்/வங்கி கொடுத்து நேரடியாகப் புதிய நகை வாங்குதல்</option>
                      <option value="PAYMENT_SETTLEMENT">⚖️ நிலுவைப் பணம் / வங்கித் தீர்வு (Settlement)</option>
                    </select>
                  </div>
                  <div class="bg-white p-2.5 rounded-xl border border-amber-300 flex flex-col justify-center">
                    <span class="text-[10px] text-slate-500 font-bold">வியாபாரியின் நடப்பு இருப்பு:</span>
                    <span id="hb_vnd_live_bal_txt" class="font-black text-slate-800">-</span>
                  </div>
                </div>

                <!-- வியாபார கட்டி விற்பனை + Testing Purity -->
                <div id="hb_box_melt_sale" class="hidden grid grid-cols-1 sm:grid-cols-4 gap-3 bg-white p-3 rounded-xl border border-purple-200">
                  <div>
                    <label class="block font-bold text-slate-700 mb-1">விற்கும் Melting Batch *</label>
                    <select id="hb_txn_melt_id" onchange="window.onSaleMeltBatchChanged()" class="w-full border p-2 rounded-xl bg-purple-50 font-bold"></select>
                  </div>
                  <div>
                    <label class="block font-bold text-purple-900 mb-1">டெஸ்டிங் பியூரிட்டி (Testing Purity %) *</label>
                    <input type="number" step="0.01" id="hb_txn_test_purity" oninput="window.calcBullionSalePreview()" placeholder="எ.கா: 91.60" class="w-full border-2 border-purple-400 p-2 rounded-xl font-black text-brand-violet">
                  </div>
                  <div>
                    <label class="block font-bold text-slate-700 mb-1">100% கோல்டு விலை (₹/g) *</label>
                    <input type="number" step="0.01" id="hb_txn_rate_100" oninput="window.calcBullionSalePreview()" placeholder="எ.கா: 8100" class="w-full border p-2 rounded-xl font-black text-emerald-700">
                  </div>
                  <div id="hb_sale_calc_preview" class="p-2 bg-emerald-50 rounded-xl border border-emerald-200 font-mono text-[11px] font-bold text-emerald-950">
                    Fine: 0g | மொத்தம்: ₹0 | முன்பணம் கழிவு: ₹0 | நிகர வரவு: ₹0
                  </div>
                </div>

                <div id="hb_box_pure_issue" class="hidden bg-white p-3 rounded-xl border border-emerald-200">
                  <label class="block font-bold text-slate-700 mb-1">ஆசாரியிடம் ஒப்படைக்கும் 100% தூய தங்க Batch *</label>
                  <select id="hb_txn_refine_id" class="w-full border p-2 rounded-xl bg-emerald-50 font-bold"></select>
                </div>

                <div id="hb_box_ornaments" class="hidden bg-white p-3 rounded-xl border-2 border-indigo-200 space-y-2.5">
                  <div class="font-black text-indigo-950">💍 வாங்கும் புதிய நகைகள் விவரம்:</div>
                  <div class="grid grid-cols-2 sm:grid-cols-6 gap-2">
                    <input type="text" id="hb_orn_type" placeholder="நகை பெயர் (Chain/Ring) *" class="border p-2 rounded-xl">
                    <input type="number" id="hb_orn_qty" value="1" min="1" placeholder="எண்" class="border p-2 rounded-xl text-center">
                    <input type="number" step="0.001" id="hb_orn_gross" placeholder="மொத்த எடை (g) *" class="border p-2 rounded-xl text-right">
                    <input type="number" step="0.001" id="hb_orn_net" placeholder="நிகர எடை (g) *" class="border p-2 rounded-xl text-right font-bold">
                    <select id="hb_orn_purity" class="border p-2 rounded-xl font-bold bg-white">
                      <option value="916">916 (22CT)</option>
                      <option value="18CT">18CT</option>
                      <option value="999">999 (24K)</option>
                    </select>
                    <button type="button" onclick="window.addBullionOrnamentRow()" style="background-color:#4f46e5;color:#fff;" class="py-2 px-2 rounded-xl font-black cursor-pointer">+ நகை சேர்</button>
                  </div>
                  <div id="hb_orn_list_preview" class="text-[11px] text-slate-700 space-y-1"></div>
                  <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
                    <div id="hb_making_chg_box">
                      <label class="block font-bold text-slate-700 mb-1">மொத்த செய்கூலி (Making Charges ₹) *</label>
                      <input type="number" step="0.01" id="hb_txn_making_chg" value="0" class="w-full border p-2 rounded-xl font-bold text-rose-600">
                    </div>
                    <div id="hb_cash_purchase_amt_box" class="hidden">
                      <label class="block font-bold text-slate-700 mb-1">மொத்த நகை கொள்முதல் விலை (₹) *</label>
                      <input type="number" step="0.01" id="hb_txn_total_purchase_amt" value="0" class="w-full border p-2 rounded-xl font-bold text-rose-600">
                    </div>
                  </div>
                </div>

                <div class="grid grid-cols-1 sm:grid-cols-4 gap-3 bg-white p-3 rounded-xl border border-amber-200">
                  <div id="hb_settle_dir_box" class="hidden">
                    <label class="block font-bold text-slate-700 mb-1">தீர்வு திசை:</label>
                    <select id="hb_txn_settle_dir" class="w-full border p-2 rounded-xl font-bold">
                      <option value="PAID_TO_VENDOR">நாம் வியாபாரிக்குக் கொடுத்தது (-)</option>
                      <option value="RECEIVED_FROM_VENDOR">வியாபாரியிடம் பெற்றது (+)</option>
                    </select>
                  </div>
                  <div>
                    <label class="block font-bold text-slate-700 mb-1">இப்போது பெற்ற / கொடுத்த தொகை (₹):</label>
                    <input type="number" step="0.01" id="hb_txn_net_cash_bank" value="0" class="w-full border-2 border-emerald-300 p-2 rounded-xl font-black text-emerald-800">
                  </div>
                  <div>
                    <label class="block font-bold text-slate-700 mb-1">பரிவர்த்தனை முறை:</label>
                    <select id="hb_txn_pay_mode" onchange="window.toggleBullionBankSelect()" class="w-full border p-2 rounded-xl font-bold">
                      <option value="NONE">பணம் இல்லை (கணக்கில் மட்டும்)</option>
                      <option value="CASH">💵 ரொக்கம் (HQ Cash)</option>
                      <option value="BANK">🏦 வங்கி (Company Bank)</option>
                    </select>
                  </div>
                  <div id="hb_txn_bank_box" class="hidden">
                    <label class="block font-bold text-slate-700 mb-1">நிறுவன வங்கி & UTR:</label>
                    <div class="flex gap-1">
                      <select id="hb_txn_bank_id" class="w-1/2 border p-2 rounded-xl font-bold text-[11px]"></select>
                      <input type="text" id="hb_txn_bank_ref" placeholder="UTR No" class="w-1/2 border p-2 rounded-xl font-mono text-[11px]">
                    </div>
                  </div>
                  <div>
                    <label class="block font-bold text-slate-700 mb-1">குறிப்புகள்:</label>
                    <input type="text" id="hb_txn_remarks" placeholder="குறிப்பு..." class="w-full border p-2 rounded-xl">
                  </div>
                </div>

                <div class="flex justify-end">
                  <button type="button" onclick="window.submitBullionVendorTransaction()" style="background-color:#059669;color:#fff;" class="px-6 py-2.5 rounded-xl font-black shadow cursor-pointer">
                    💾 வியாபாரி பரிவர்த்தனையைப் பதிவு செய்
                  </button>
                </div>
              </div>

              <div class="overflow-x-auto border-2 border-purple-100 rounded-2xl">
                <table class="w-full text-left text-xs">
                  <thead class="bg-purple-100 text-brand-violet">
                    <tr>
                      <th class="p-2.5">Code & பெயர்</th>
                      <th class="p-2.5">வகை & மொபைல்</th>
                      <th class="p-2.5 text-right">பண இருப்பு (₹)</th>
                      <th class="p-2.5 text-right">100% தங்க இருப்பு (g)</th>
                      <th class="p-2.5 text-center">லெட்ஜர்</th>
                    </tr>
                  </thead>
                  <tbody id="hbVendorsListTbody" class="divide-y divide-purple-100"></tbody>
                </table>
              </div>

              <div id="hbVendorLedgerBox" class="hidden bg-slate-50 p-4 rounded-2xl border-2 border-brand-violet space-y-2">
                <div class="flex justify-between items-center">
                  <h4 id="hbVendorLedgerTitle" class="font-black text-brand-violet text-sm">வியாபாரி லெட்ஜர்</h4>
                  <button type="button" onclick="document.getElementById('hbVendorLedgerBox').classList.add('hidden')" class="text-rose-600 font-bold cursor-pointer">மூடு ✕</button>
                </div>
                <div class="overflow-x-auto bg-white rounded-xl border">
                  <table class="w-full text-left text-[11px]">
                    <thead class="bg-purple-900 text-yellow-300">
                      <tr>
                        <th class="p-2">தேதி & எண்</th>
                        <th class="p-2">நடவடிக்கை</th>
                        <th class="p-2 text-right">கட்டி / நகை (g)</th>
                        <th class="p-2 text-right">Fine 100% (g)</th>
                        <th class="p-2 text-right">மொத்த மதிப்பு (₹)</th>
                        <th class="p-2 text-right">முன்பணம் கழிவு (₹)</th>
                        <th class="p-2 text-right">ரொக்கம்/வங்கி (₹)</th>
                        <th class="p-2">குறிப்பு</th>
                      </tr>
                    </thead>
                    <tbody id="hbVendorLedgerTbody" class="divide-y"></tbody>
                  </table>
                </div>
              </div>
            </div>

            <!-- ==================== டேப் 4: புதிய நகை விற்பனை இருப்பு (RETAIL STOCK) ==================== -->
            <div id="hbSec_STOCK" class="hidden space-y-3 text-xs">
              <div class="font-black text-indigo-950 text-sm">💍 விற்க உள்ள கையிருப்பு நகைகள் & கிளை ஒதுக்கீடு</div>
              <div class="overflow-x-auto border-2 border-indigo-200 rounded-2xl">
                <table class="w-full text-left text-xs">
                  <thead class="bg-indigo-100 text-indigo-950">
                    <tr>
                      <th class="p-2.5">Tag No</th>
                      <th class="p-2.5">நகை & எடை</th>
                      <th class="p-2.5">தரம்</th>
                      <th class="p-2.5">நிலை</th>
                      <th class="p-2.5 text-center">கிளைக்கு விற்பனை ஒதுக்கீடு</th>
                    </tr>
                  </thead>
                  <tbody id="hbRetailStockTbody" class="divide-y divide-indigo-100"></tbody>
                </table>
              </div>
            </div>

          </div>
        `;
        const refTab = document.getElementById('misTab') || document.getElementById('hqApprovalTab') || mainDash.lastElementChild;
        if (refTab && refTab.parentElement) refTab.parentElement.appendChild(sec);
        else mainDash.appendChild(sec);
      }

      // 3. 5 தனித்தனிப் பணியாளர் அனுமதிகளின்படி உள் டேப்களை மட்டும் காட்டுதல்
      const tabPerms = [
        { key: 'MELT', allow: bp.melt },
        { key: 'REFINE', allow: bp.refine },
        { key: 'VENDOR', allow: bp.vendor },
        { key: 'STOCK', allow: bp.stock }
      ];

      let firstAllowedKey = null;
      tabPerms.forEach(tp => {
        const btn = document.getElementById(`hbTabBtn_${tp.key}`);
        const sec = document.getElementById(`hbSec_${tp.key}`);
        if (btn) btn.style.display = tp.allow ? '' : 'none';
        if (!tp.allow && sec) sec.classList.add('hidden');
        if (tp.allow && !firstAllowedKey) firstAllowedKey = tp.key;
      });

      if (firstAllowedKey && !window._activeBullionInnerTab) {
        window.switchHqBullionTab(firstAllowedKey);
      }
    }

    window.switchHqBullionTab = function(tabKey) {
      const bp = getBullionPerms();
      const mapAllow = { MELT: bp.melt, REFINE: bp.refine, VENDOR: bp.vendor, STOCK: bp.stock };
      if (!mapAllow[tabKey]) return;

      window._activeBullionInnerTab = tabKey;
      ['MELT', 'REFINE', 'VENDOR', 'STOCK'].forEach(k => {
        const sec = document.getElementById(`hbSec_${k}`);
        const btn = document.getElementById(`hbTabBtn_${k}`);
        if (sec) sec.classList.toggle('hidden', k !== tabKey);
        if (btn && mapAllow[k]) {
          btn.className = (k === tabKey)
            ? 'px-4 py-2 rounded-xl brand-gradient-gold-btn border border-yellow-500 font-black cursor-pointer shadow'
            : 'px-4 py-2 rounded-xl bg-purple-100 text-brand-violet border border-purple-200 font-bold cursor-pointer';
        }
      });
    };

    window.loadHqBullionHubData = async function() {
      buildBullionTopTabAndPage();
      const bp = getBullionPerms();
      if (!bp.dash) return;

      try {
        const [sumRes, vndRes] = await Promise.all([
          fetch('/api/hq/bullion/summary?t=' + Date.now()),
          fetch('/api/hq/bullion/vendors?t=' + Date.now())
        ]);
        const sumData = await sumRes.json();
        const vndData = await vndRes.json();
        hbVendorsCache = vndData.data || [];

        const cards = sumData.cards || {};
        document.getElementById('hb_stat_raw').innerText = `${Number(cards.raw_old_gold_grams || 0).toFixed(3)} g`;
        document.getElementById('hb_stat_raw_cnt').innerText = `${cards.raw_old_gold_count || 0} நகைகள் | Testing Bit: ${Number(cards.testing_bits_grams || 0).toFixed(3)}g`;
        document.getElementById('hb_stat_melted').innerText = `${Number(cards.melted_bar_grams || 0).toFixed(3)} g`;
        document.getElementById('hb_stat_melted_fine').innerText = `Fine (100%): ${Number(cards.melted_fine_equivalent_grams || 0).toFixed(3)} g`;
        document.getElementById('hb_stat_pure').innerText = `${Number(cards.pure_100_gold_grams || 0).toFixed(3)} g`;
        document.getElementById('hb_stat_hq_retail').innerText = `${Number(cards.hq_retail_stock_grams || 0).toFixed(3)} g`;
        document.getElementById('hb_stat_br_retail').innerText = `${Number(cards.branch_allocated_stock_grams || 0).toFixed(3)} g`;

        renderMeltingV2(sumData.raw_items || [], sumData.available_testing_bits || [], sumData.melted_batches || [], hbVendorsCache);
        renderRefiningV2(sumData.melted_batches || [], sumData.refined_batches || []);
        renderVendorsV2(hbVendorsCache, sumData.melted_batches || [], sumData.refined_batches || []);
        await renderRetailStockV2(sumData.retail_stock || []);
      } catch (e) { console.error(e); }
    };

    function renderMeltingV2(rawItems, testingBits, meltedBatches, vendors) {
      // Quick Advance வியாபாரிகள் Dropdown
      const qVnd = document.getElementById('hb_qadv_vendor');
      if (qVnd) {
        qVnd.innerHTML = `<option value="">-- வியாபாரி தேர்வு --</option>` +
          vendors.map(v => `<option value="${v.id}">${v.vendor_name} (${v.vendor_code})</option>`).join('');
      }
      const qBk = document.getElementById('hb_qadv_bank_id');
      if (qBk && Array.isArray(companyBanksCache)) {
        qBk.innerHTML = companyBanksCache.map(b => `<option value="${b.id}">${b.bank_name} (${b.account_no.slice(-4)})</option>`).join('');
      }
        // A. GP பழைய நகைகள் + ஏலத்தில் விற்பனை/உருக்க எடுக்கப்பட்ட நகைகள்
      const rawTbody = document.getElementById('hbRawMeltItemsTbody');
      if (rawTbody) {
        rawTbody.innerHTML = rawItems.length === 0
          ? `<tr><td colspan="5" class="p-3 text-center text-slate-400">உருக்க வேண்டிய பழைய நகைகள் இல்லை</td></tr>`
          : rawItems.map(it => {
              const isAucItem = Boolean(it.is_auction_item) || String(it.item_tag_no || '').startsWith('AUC-TAG');
              const aucTagHtml = isAucItem
                ? ` <span class="px-1.5 py-0.2 bg-fuchsia-100 text-fuchsia-900 border border-fuchsia-300 rounded text-[9px] font-black">🔨 ஏல நகை</span>`
                : '';
              const photoBtnHtml = it.item_photo
                ? ` <button type="button" onclick="if(typeof previewDocImage==='function') previewDocImage('${it.item_photo}')" class="text-[10px] underline text-purple-800 font-bold cursor-pointer">📸</button>`
                : '';
              return `
                <tr class="${isAucItem ? 'bg-fuchsia-50/40' : ''}">
                  <td class="p-2 text-center"><input type="checkbox" class="hb-melt-chk" value="${it.id}" data-wt="${it.net_weight}" onchange="window.calcMeltingPreview()"></td>
                  <td class="p-2 font-mono font-bold text-brand-violet">${it.item_tag_no}</td>
                  <td class="p-2 font-bold">${it.item_type} (${it.quantity || 1})${aucTagHtml}${photoBtnHtml}</td>
                  <td class="p-2">${it.purity}</td>
                  <td class="p-2 text-right font-mono font-bold">${Number(it.net_weight || 0).toFixed(3)}</td>
                </tr>
              `;
            }).join('');
      }

      // B. முந்தைய பேட்ச்களின் டெஸ்டிங் கட்டிகள் (Testing Bits)
      const tbTbody = document.getElementById('hbTestingBitsTbody');
      if (tbTbody) {
        tbTbody.innerHTML = testingBits.length === 0
          ? `<tr><td colspan="5" class="p-3 text-center text-slate-400">மறுசுழற்சிக்கான டெஸ்டிங் கட்டிகள் இல்லை</td></tr>`
          : testingBits.map(tb => {
              const pur = parseFloat(tb.average_purity_pct || 0);
              const purTxt = pur > 0 ? `<span class="px-2 py-0.5 bg-emerald-100 text-emerald-900 rounded font-black">${pur}%</span>` : `<span class="px-2 py-0.5 bg-amber-100 text-amber-900 rounded font-bold">பதியப்படவில்லை</span>`;
              return `
                <tr class="bg-purple-50/40">
                  <td class="p-2 text-center"><input type="checkbox" class="hb-tbit-chk" value="${tb.id}" data-wt="${tb.testing_bit_weight}" onchange="window.calcMeltingPreview()"></td>
                  <td class="p-2 font-mono font-black text-brand-violet">${tb.batch_no} (Testing Bit)</td>
                  <td class="p-2 font-mono">${tb.melt_date}</td>
                  <td class="p-2 text-center">${purTxt}</td>
                  <td class="p-2 text-right font-mono font-black text-purple-900">${Number(tb.testing_bit_weight || 0).toFixed(3)}</td>
                </tr>
              `;
            }).join('');
      }

      // உருக்கிய பேட்ச்கள் பட்டியல் + விரைவு Touch % பொத்தான்
      const mbTbody = document.getElementById('hbMeltedBatchesTbody');
      if (mbTbody) {
        mbTbody.innerHTML = meltedBatches.length === 0
          ? `<tr><td colspan="8" class="p-4 text-center text-slate-400">உருக்குதல் பதிவுகள் இல்லை</td></tr>`
          : meltedBatches.map(m => {
              const tBit = Number(m.testing_bit_weight || 0);
              const tBar = Number(m.trade_bar_weight || m.melted_bar_weight || 0);
              const pur = Number(m.average_purity_pct || 0);
              return `
                <tr>
                  <td class="p-2.5 font-mono font-black text-brand-violet">${m.batch_no}<span class="block text-[10px] text-slate-500 font-normal">${m.melt_date}</span></td>
                  <td class="p-2.5 text-right font-mono">${Number(m.input_total_net_weight).toFixed(3)}</td>
                  <td class="p-2.5 text-right font-mono font-bold text-purple-900">${tBit.toFixed(3)} <span class="text-[9px] block text-slate-500">${m.testing_bit_status || ''}</span></td>
                  <td class="p-2.5 text-right font-mono font-black text-emerald-800">${tBar.toFixed(3)}</td>
                  <td class="p-2.5 text-right font-mono text-rose-600">${Number(m.melting_loss_grams).toFixed(3)}</td>
                  <td class="p-2.5 text-center">
                    <b>${pur > 0 ? pur + '%' : 'நிலுவை'}</b>
                    <button type="button" onclick="window.quickUpdateBatchPurity(${m.id}, '${m.batch_no}', ${pur})" class="ml-1 px-2 py-0.5 bg-amber-100 hover:bg-amber-200 text-amber-950 rounded text-[10px] font-bold cursor-pointer">✏️ Touch %</button>
                  </td>
                  <td class="p-2.5 text-right font-mono font-black text-emerald-700">${Number(m.fine_gold_grams).toFixed(3)}</td>
                  <td class="p-2.5 text-center"><span class="px-2 py-0.5 rounded font-bold text-[10px] ${m.status === 'MELTED_BAR' ? 'bg-amber-100 text-amber-900' : 'bg-slate-100 text-slate-700'}">${m.status}</span></td>
                </tr>
              `;
            }).join('');
      }
      window.calcMeltingPreview();
    }

    window.toggleAllMeltItems = function(checked) {
      document.querySelectorAll('.hb-melt-chk').forEach(c => { c.checked = checked; });
      window.calcMeltingPreview();
    };

    window.calcMeltingPreview = function() {
      let inWt = 0;
      document.querySelectorAll('.hb-melt-chk:checked').forEach(c => { inWt += parseFloat(c.dataset.wt || 0); });
      document.querySelectorAll('.hb-tbit-chk:checked').forEach(c => { inWt += parseFloat(c.dataset.wt || 0); });

      const inEl = document.getElementById('hb_melt_in_wt');
      if (inEl) inEl.value = `${inWt.toFixed(3)} g`;

      const testWt = parseFloat(document.getElementById('hb_melt_test_wt')?.value) || 0;
      const tradeWt = parseFloat(document.getElementById('hb_melt_trade_wt')?.value) || 0;
      const purity = parseFloat(document.getElementById('hb_melt_purity')?.value) || 0;
      const loss = Math.max(0, inWt - (testWt + tradeWt));
      const fine = purity > 0 ? (tradeWt * purity) / 100 : 0;

      const prev = document.getElementById('hb_melt_preview');
      if (prev) prev.innerText = `கழிவு: ${loss.toFixed(3)}g | Fine: ${fine.toFixed(3)}g`;
    };

    window.submitGoldMeltingBatch = async function() {
      const itemIds = Array.from(document.querySelectorAll('.hb-melt-chk:checked')).map(c => parseInt(c.value));
      const tBitIds = Array.from(document.querySelectorAll('.hb-tbit-chk:checked')).map(c => parseInt(c.value));
      const testWt = parseFloat(document.getElementById('hb_melt_test_wt')?.value) || 0;
      const tradeWt = parseFloat(document.getElementById('hb_melt_trade_wt')?.value) || 0;
      const purity = parseFloat(document.getElementById('hb_melt_purity')?.value) || 0;
      const remarks = document.getElementById('hb_melt_remarks')?.value.trim() || '';

      if ((itemIds.length === 0 && tBitIds.length === 0) || tradeWt <= 0) {
        return alert("உருக்க வேண்டிய நகைகள்/கட்டிகள் மற்றும் வியாபார கட்டி எடையை உள்ளிடவும்.");
      }

      const res = await fetch('/api/hq/bullion/melt', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          item_ids: itemIds,
          testing_batch_ids: tBitIds,
          testing_bit_weight: testWt,
          trade_bar_weight: tradeWt,
          average_purity_pct: purity,
          remarks: remarks,
          staff_id: currentUser?.id || 1
        })
      });
      const out = await res.json();
      alert(res.ok ? out.message : ("❌ " + (out.detail || "பிழை")));
      if (res.ok) {
        document.getElementById('hb_melt_test_wt').value = '0';
        document.getElementById('hb_melt_trade_wt').value = '';
        document.getElementById('hb_melt_purity').value = '';
        document.getElementById('hb_melt_remarks').value = '';
        await window.loadHqBullionHubData();
      }
    };

    window.quickUpdateBatchPurity = async function(batchId, batchNo, curPur) {
      const val = prompt(`${batchNo} — ஆய்வக டச் பரிசோதனை தரம் (Testing Purity %) உள்ளிடவும்:`, curPur > 0 ? curPur : '');
      if (val === null) return;
      const pur = parseFloat(val) || 0;
      if (pur <= 0 || pur > 100) return alert("சரியான சதவீதம் (0 - 100) உள்ளிடவும்.");

      const res = await fetch(`/api/hq/bullion/melt/${batchId}/update-purity`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ testing_purity_pct: pur })
      });
      const out = await res.json();
      alert(res.ok ? out.message : ("❌ " + out.detail));
      if (res.ok) await window.loadHqBullionHubData();
    };

    window.submitQuickMeltingAdvance = async function() {
      const vid = parseInt(document.getElementById('hb_qadv_vendor')?.value) || 0;
      const amt = parseFloat(document.getElementById('hb_qadv_amt')?.value) || 0;
      const mode = document.getElementById('hb_qadv_mode')?.value || 'CASH';
      const bankId = parseInt(document.getElementById('hb_qadv_bank_id')?.value) || 0;
      const ref = document.getElementById('hb_qadv_ref')?.value.trim() || '-';

      if (!vid || amt <= 0) return alert("வியாபாரி மற்றும் முன்பணத் தொகையை உள்ளிடவும்.");

      const res = await fetch('/api/hq/bullion/vendor-transaction', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          vendor_id: vid,
          txn_type: 'ADVANCE_RECEIVED',
          net_cash_or_bank_inr: amt,
          payment_mode: mode,
          company_bank_id: bankId,
          bank_ref_no: ref,
          remarks: 'உருக்குதல் போது பெற்ற முன்பணம்',
          staff_id: currentUser?.id || 1
        })
      });
      const out = await res.json();
      alert(res.ok ? out.message : ("❌ " + out.detail));
      if (res.ok) {
        document.getElementById('hb_qadv_amt').value = '';
        await window.loadHqBullionHubData();
      }
    };

    function renderRefiningV2(meltedBatches, refinedBatches) {
      const avail = meltedBatches.filter(m => m.status === 'MELTED_BAR');
      const selBox = document.getElementById('hbRefineSelectList');
      if (selBox) {
        selBox.innerHTML = avail.length === 0
          ? `<p class="text-slate-400 col-span-3">சுத்திகரிக்கத் தயாரான வியாபார கட்டி Batch இல்லை</p>`
          : avail.map(m => {
              const tBar = Number(m.trade_bar_weight || m.melted_bar_weight || 0);
              return `
                <label class="p-2.5 bg-white rounded-xl border border-emerald-300 flex items-center gap-2 cursor-pointer">
                  <input type="checkbox" class="hb-ref-chk" value="${m.id}">
                  <div>
                    <b class="text-brand-violet font-mono">${m.batch_no}</b>
                    <span class="block text-[11px]">வியாபார கட்டி: <b>${tBar.toFixed(3)}g</b> (${m.average_purity_pct || 0}%)</span>
                  </div>
                </label>
              `;
            }).join('');
      }

      const refTbody = document.getElementById('hbRefinedBatchesTbody');
      if (refTbody) {
        refTbody.innerHTML = refinedBatches.length === 0
          ? `<tr><td colspan="6" class="p-4 text-center text-slate-400">சுத்திகரிப்புப் பதிவுகள் இல்லை</td></tr>`
          : refinedBatches.map(r => `
              <tr>
                <td class="p-2.5 font-mono font-black text-emerald-800">${r.refine_no}</td>
                <td class="p-2.5 font-mono">${r.refine_date}</td>
                <td class="p-2.5 text-right font-mono">${Number(r.input_bar_weight).toFixed(3)}</td>
                <td class="p-2.5 text-right font-mono font-black text-emerald-700">${Number(r.refined_pure_grams).toFixed(3)}</td>
                <td class="p-2.5 text-right font-mono text-rose-600">${Number(r.refining_loss_grams).toFixed(3)}</td>
                <td class="p-2.5 text-center"><span class="px-2 py-0.5 rounded font-bold text-[10px] ${r.status === 'AVAILABLE' ? 'bg-emerald-100 text-emerald-900' : 'bg-slate-100 text-slate-700'}">${r.status}</span></td>
              </tr>
            `).join('');
      }
    }

    window.submitGoldRefiningBatch = async function() {
      const mIds = Array.from(document.querySelectorAll('.hb-ref-chk:checked')).map(c => parseInt(c.value));
      const pureWt = parseFloat(document.getElementById('hb_ref_pure_wt')?.value) || 0;
      const chg = parseFloat(document.getElementById('hb_ref_chg')?.value) || 0;
      const rem = document.getElementById('hb_ref_remarks')?.value.trim() || '';

      if (mIds.length === 0 || pureWt <= 0) return alert("Batch மற்றும் 100% தங்க எடையை உள்ளிடவும்.");

      const res = await fetch('/api/hq/bullion/refine', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          melting_batch_ids: mIds,
          refined_pure_grams: pureWt,
          refining_charge_inr: chg,
          remarks: rem,
          staff_id: currentUser?.id || 1
        })
      });
      const out = await res.json();
      alert(res.ok ? out.message : ("❌ " + out.detail));
      if (res.ok) {
        document.getElementById('hb_ref_pure_wt').value = '';
        await window.loadHqBullionHubData();
      }
    };

    function renderVendorsV2(vendors, meltedBatches, refinedBatches) {
      const vSel = document.getElementById('hb_txn_vendor_id');
      if (vSel) {
        const prev = vSel.value;
        vSel.innerHTML = `<option value="">-- வியாபாரி / ஆசாரி தேர்வு --</option>` +
          vendors.map(v => `<option value="${v.id}">${v.vendor_name} (${v.vendor_code})</option>`).join('');
        if (prev && vendors.some(v => String(v.id) === prev)) vSel.value = prev;
      }

      const mSel = document.getElementById('hb_txn_melt_id');
      if (mSel) {
        const availMelt = meltedBatches.filter(m => m.status === 'MELTED_BAR');
        mSel.innerHTML = `<option value="">-- Melting Batch தேர்வு --</option>` +
          availMelt.map(m => {
            const tBar = Number(m.trade_bar_weight || m.melted_bar_weight || 0);
            return `<option value="${m.id}" data-bar="${tBar}" data-pur="${m.average_purity_pct || 0}">${m.batch_no} | வியாபார கட்டி: ${tBar.toFixed(3)}g (${m.average_purity_pct || 0}%)</option>`;
          }).join('');
      }

      const rSel = document.getElementById('hb_txn_refine_id');
      if (rSel) {
        const availRef = refinedBatches.filter(r => r.status === 'AVAILABLE');
        rSel.innerHTML = `<option value="">-- 100% தங்க Batch தேர்வு --</option>` +
          availRef.map(r => `<option value="${r.id}">${r.refine_no} | 100% தூய தங்கம்: ${r.refined_pure_grams}g</option>`).join('');
      }

      const bSel = document.getElementById('hb_txn_bank_id');
      if (bSel && Array.isArray(companyBanksCache)) {
        bSel.innerHTML = companyBanksCache.map(b => `<option value="${b.id}">${b.bank_name} (${b.account_no.slice(-4)})</option>`).join('');
      }

      const vTbody = document.getElementById('hbVendorsListTbody');
      if (vTbody) {
        vTbody.innerHTML = vendors.length === 0
          ? `<tr><td colspan="5" class="p-4 text-center text-slate-400">வியாபாரிகள் இன்னும் சேர்க்கப்படவில்லை</td></tr>`
          : vendors.map(v => {
              const cBal = parseFloat(v.cash_balance || 0);
              const gBal = parseFloat(v.gold_balance_grams || 0);
              const cLabel = cBal < 0
                ? `<span class="text-amber-800 font-black">முன்பணம் / தரவேண்டியது: ₹${Math.abs(cBal).toLocaleString('en-IN')}</span>`
                : (cBal > 0 ? `<span class="text-emerald-700 font-black">வரவேண்டியது: ₹${cBal.toLocaleString('en-IN')}</span>` : '₹ 0.00');
              return `
                <tr>
                  <td class="p-2.5"><span class="font-mono text-[10px] text-purple-800 block">${v.vendor_code}</span><b>${v.vendor_name}</b></td>
                  <td class="p-2.5">${v.vendor_type}<br><span class="font-mono text-[11px]">${v.mobile || '-'}</span></td>
                  <td class="p-2.5 text-right font-mono">${cLabel}</td>
                  <td class="p-2.5 text-right font-mono font-black text-brand-violet">${gBal.toFixed(3)} g</td>
                  <td class="p-2.5 text-center">
                    <button type="button" onclick="window.openBullionVendorLedger(${v.id})" class="px-3 py-1 bg-purple-100 hover:bg-purple-200 text-brand-violet rounded-lg font-bold cursor-pointer">📜 லெட்ஜர்</button>
                  </td>
                </tr>
              `;
            }).join('');
      }
      window.toggleBullionTxnFields();
    }

    window.createBullionVendorAdmin = async function() {
      const name = document.getElementById('hb_vnd_name')?.value.trim();
      if (!name) return alert("வியாபாரி பெயரை உள்ளிடவும்!");
      const res = await fetch('/api/hq/bullion/vendor/create', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          vendor_name: name,
          vendor_type: document.getElementById('hb_vnd_type')?.value || 'BOTH',
          mobile: document.getElementById('hb_vnd_mobile')?.value.trim(),
          gst_no: document.getElementById('hb_vnd_gst')?.value.trim()
        })
      });
      const out = await res.json();
      alert(res.ok ? out.message : ("❌ " + out.detail));
      if (res.ok) {
        document.getElementById('hb_vnd_name').value = '';
        document.getElementById('hb_vnd_mobile').value = '';
        document.getElementById('hb_vnd_gst').value = '';
        await window.loadHqBullionHubData();
      }
    };

    window.onBullionVendorSelected = function() {
      const vid = document.getElementById('hb_txn_vendor_id')?.value;
      const v = hbVendorsCache.find(x => String(x.id) === String(vid));
      const txt = document.getElementById('hb_vnd_live_bal_txt');
      if (!txt) return;
      if (!v) { txt.innerText = '-'; return; }
      const cBal = parseFloat(v.cash_balance || 0);
      const gBal = parseFloat(v.gold_balance_grams || 0);
      const cashStr = cBal < 0 ? `முன்பணம்/தரவேண்டியது: ₹${Math.abs(cBal).toLocaleString('en-IN')}` : `வரவேண்டியது: ₹${cBal.toLocaleString('en-IN')}`;
      txt.innerText = `${cashStr} | 100% தங்கம்: ${gBal.toFixed(3)}g`;
      window.calcBullionSalePreview();
    };

    window.onSaleMeltBatchChanged = function() {
      const mSel = document.getElementById('hb_txn_melt_id');
      const opt = mSel?.options[mSel.selectedIndex];
      const existingPur = parseFloat(opt?.dataset?.pur || 0);
      const purInput = document.getElementById('hb_txn_test_purity');
      if (purInput && existingPur > 0) purInput.value = existingPur;
      window.calcBullionSalePreview();
    };

    window.toggleBullionTxnFields = function() {
      const t = document.getElementById('hb_txn_type')?.value;
      document.getElementById('hb_box_melt_sale')?.classList.toggle('hidden', t !== 'MELTED_GOLD_SALE');
      document.getElementById('hb_box_pure_issue')?.classList.toggle('hidden', t !== 'PURE_GOLD_ISSUED');
      document.getElementById('hb_box_ornaments')?.classList.toggle('hidden', t !== 'ORNAMENT_PURCHASE_GOLD' && t !== 'ORNAMENT_PURCHASE_CASH');
      document.getElementById('hb_making_chg_box')?.classList.toggle('hidden', t !== 'ORNAMENT_PURCHASE_GOLD');
      document.getElementById('hb_cash_purchase_amt_box')?.classList.toggle('hidden', t !== 'ORNAMENT_PURCHASE_CASH');
      document.getElementById('hb_settle_dir_box')?.classList.toggle('hidden', t !== 'PAYMENT_SETTLEMENT');
    };

    window.toggleBullionBankSelect = function() {
      const mode = document.getElementById('hb_txn_pay_mode')?.value;
      document.getElementById('hb_txn_bank_box')?.classList.toggle('hidden', mode !== 'BANK');
    };

    window.calcBullionSalePreview = function() {
      const mSel = document.getElementById('hb_txn_melt_id');
      const opt = mSel?.options[mSel.selectedIndex];
      const tBar = parseFloat(opt?.dataset?.bar || 0);
      const testPur = parseFloat(document.getElementById('hb_txn_test_purity')?.value) || 0;
      const rate100 = parseFloat(document.getElementById('hb_txn_rate_100')?.value) || 0;

      const fine = (tBar * testPur) / 100;
      const vid = document.getElementById('hb_txn_vendor_id')?.value;
      const v = hbVendorsCache.find(x => String(x.id) === String(vid));
      const cBal = parseFloat(v?.cash_balance || 0);

      const totVal = Math.round(fine * rate100);
      const advDed = cBal < 0 ? Math.min(Math.abs(cBal), totVal) : 0;
      const netRec = Math.max(0, totVal - advDed);

      const prev = document.getElementById('hb_sale_calc_preview');
      if (prev) {
        prev.innerText = `Fine: ${fine.toFixed(3)}g | மொத்தம்: ₹${totVal.toLocaleString('en-IN')} | முன்பணம் கழிவு: ₹${advDed.toLocaleString('en-IN')} | நிகர வரவு: ₹${netRec.toLocaleString('en-IN')}`;
      }
      const netInput = document.getElementById('hb_txn_net_cash_bank');
      if (netInput && totVal > 0) netInput.value = netRec;
    };

    window.addBullionOrnamentRow = function() {
      const type = document.getElementById('hb_orn_type')?.value.trim();
      const qty = parseInt(document.getElementById('hb_orn_qty')?.value) || 1;
      const gross = parseFloat(document.getElementById('hb_orn_gross')?.value) || 0;
      const net = parseFloat(document.getElementById('hb_orn_net')?.value) || 0;
      const purity = document.getElementById('hb_orn_purity')?.value || '916';

      if (!type || gross <= 0 || net <= 0) return alert("நகை பெயர் மற்றும் எடையை உள்ளிடவும்.");
      hbNewOrnamentsDraft.push({ item_type: type, quantity: qty, gross_weight: gross, net_weight: net, purity: purity });

      document.getElementById('hb_orn_type').value = '';
      document.getElementById('hb_orn_gross').value = '';
      document.getElementById('hb_orn_net').value = '';

      const box = document.getElementById('hb_orn_list_preview');
      if (box) {
        box.innerHTML = hbNewOrnamentsDraft.map((o, i) =>
          `<div class="flex justify-between bg-indigo-50 px-2.5 py-1 rounded">
            <span>${i + 1}. <b>${o.item_type}</b> (${o.quantity} எண்) — Gross: ${o.gross_weight}g | Net: <b>${o.net_weight}g</b> [${o.purity}]</span>
            <button type="button" onclick="window.removeBullionOrnamentRow(${i})" class="text-rose-600 font-bold">✕</button>
          </div>`
        ).join('');
      }
    };

    window.removeBullionOrnamentRow = function(idx) {
      hbNewOrnamentsDraft.splice(idx, 1);
      const box = document.getElementById('hb_orn_list_preview');
      if (box) {
        box.innerHTML = hbNewOrnamentsDraft.map((o, i) =>
          `<div class="flex justify-between bg-indigo-50 px-2.5 py-1 rounded">
            <span>${i + 1}. <b>${o.item_type}</b> (${o.quantity}) — Net: <b>${o.net_weight}g</b> [${o.purity}]</span>
            <button type="button" onclick="window.removeBullionOrnamentRow(${i})" class="text-rose-600 font-bold">✕</button>
          </div>`
        ).join('');
      }
    };

    window.submitBullionVendorTransaction = async function() {
      const vendorId = parseInt(document.getElementById('hb_txn_vendor_id')?.value) || 0;
      const txnType = document.getElementById('hb_txn_type')?.value;
      if (!vendorId) return alert("வியாபாரியைத் தேர்வு செய்யவும்.");

      const payload = {
        vendor_id: vendorId,
        txn_type: txnType,
        melting_batch_id: document.getElementById('hb_txn_melt_id')?.value || null,
        refining_batch_id: document.getElementById('hb_txn_refine_id')?.value || null,
        testing_purity_pct: parseFloat(document.getElementById('hb_txn_test_purity')?.value) || 0,
        rate_per_gram_100: parseFloat(document.getElementById('hb_txn_rate_100')?.value) || 0,
        making_charges_inr: parseFloat(document.getElementById('hb_txn_making_chg')?.value) || 0,
        total_amount_inr: parseFloat(document.getElementById('hb_txn_total_purchase_amt')?.value) || 0,
        net_cash_or_bank_inr: parseFloat(document.getElementById('hb_txn_net_cash_bank')?.value) || 0,
        payment_mode: document.getElementById('hb_txn_pay_mode')?.value || 'NONE',
        company_bank_id: parseInt(document.getElementById('hb_txn_bank_id')?.value) || 0,
        bank_ref_no: document.getElementById('hb_txn_bank_ref')?.value.trim() || '-',
        settlement_direction: document.getElementById('hb_txn_settle_dir')?.value || 'PAID_TO_VENDOR',
        remarks: document.getElementById('hb_txn_remarks')?.value.trim() || '',
        ornaments: hbNewOrnamentsDraft,
        staff_id: currentUser?.id || 1
      };

      const res = await fetch('/api/hq/bullion/vendor-transaction', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const out = await res.json();
      alert(res.ok ? out.message : ("❌ " + (out.detail || "பிழை")));
      if (res.ok) {
        hbNewOrnamentsDraft = [];
        document.getElementById('hb_orn_list_preview').innerHTML = '';
        document.getElementById('hb_txn_net_cash_bank').value = '0';
        await window.loadHqBullionHubData();
        window.onBullionVendorSelected();
      }
    };

    window.openBullionVendorLedger = async function(vendorId) {
      const res = await fetch(`/api/hq/bullion/vendor/${vendorId}/ledger?t=` + Date.now());
      const out = await res.json();
      if (!res.ok) return alert("❌ " + (out.detail || "பிழை"));

      const v = out.vendor || {};
      const txns = out.transactions || [];
      document.getElementById('hbVendorLedgerTitle').innerText = `📜 ${v.vendor_name} (${v.vendor_code}) — தனிப்பட்ட லெட்ஜர்`;
      const tbody = document.getElementById('hbVendorLedgerTbody');
      tbody.innerHTML = txns.length === 0
        ? `<tr><td colspan="8" class="p-4 text-center text-slate-400">பரிவர்த்தனைகள் இல்லை</td></tr>`
        : txns.map(t => `
            <tr>
              <td class="p-2 font-mono">${t.txn_date}<br><b>${t.txn_no}</b></td>
              <td class="p-2 font-bold text-brand-violet">${t.txn_type}</td>
              <td class="p-2 text-right font-mono">${Number(t.gross_or_bar_grams || 0).toFixed(3)}</td>
              <td class="p-2 text-right font-mono font-bold text-emerald-700">${Number(t.fine_gold_grams || 0).toFixed(3)}</td>
              <td class="p-2 text-right font-mono">₹${Number(t.total_amount_inr || 0).toLocaleString('en-IN')}</td>
              <td class="p-2 text-right font-mono text-amber-800">₹${Number(t.advance_adjusted_inr || 0).toLocaleString('en-IN')}</td>
              <td class="p-2 text-right font-mono font-bold">₹${Number(t.net_cash_or_bank_inr || 0).toLocaleString('en-IN')} (${t.payment_mode})</td>
              <td class="p-2">${t.remarks || '-'}</td>
            </tr>
          `).join('');
      document.getElementById('hbVendorLedgerBox').classList.remove('hidden');
    };

    async function renderRetailStockV2(stockList) {
      if (!Array.isArray(branchesCache) || branchesCache.length === 0) {
        try {
          const bRes = await fetch('/api/admin/branches');
          const bData = await bRes.json();
          branchesCache = bData.data || [];
        } catch (e) {}
      }
      const brOpts = (branchesCache || []).map(b => `<option value="${b.id}">${b.branch_name} (${b.branch_code})</option>`).join('');

      const tbody = document.getElementById('hbRetailStockTbody');
      if (!tbody) return;
      tbody.innerHTML = stockList.length === 0
        ? `<tr><td colspan="5" class="p-4 text-center text-slate-400">புதிய நகை சரக்கு இருப்பு இல்லை</td></tr>`
        : stockList.map(s => {
            const isHq = s.stock_status === 'AT_HQ_STOCK';
            return `
              <tr>
                <td class="p-2.5 font-mono font-black text-brand-violet">${s.tag_no}</td>
                <td class="p-2.5"><b>${s.item_type}</b> (${s.quantity} எண்)<br><span class="font-mono text-[11px]">Net: ${Number(s.net_weight).toFixed(3)}g</span></td>
                <td class="p-2.5 font-bold">${s.purity}</td>
                <td class="p-2.5"><span class="px-2 py-0.5 rounded font-bold text-[10px] ${isHq ? 'bg-indigo-100 text-indigo-900' : 'bg-emerald-100 text-emerald-900'}">${s.stock_status}</span></td>
                <td class="p-2.5 text-center">
                  ${isHq ? `
                    <div class="flex flex-wrap items-center justify-center gap-1">
                      <select id="hb_stk_br_${s.id}" class="border rounded-lg p-1 text-[11px] font-bold bg-white">${brOpts}</select>
                      <input type="number" id="hb_stk_rate_${s.id}" value="${todayGoldRates[s.purity] || 7500}" placeholder="விலை/g" class="w-16 border rounded-lg p-1 text-[11px] text-right font-mono">
                      <input type="number" id="hb_stk_mc_${s.id}" value="0" placeholder="MC ₹" class="w-14 border rounded-lg p-1 text-[11px] text-right font-mono">
                      <button type="button" onclick="window.allocateRetailStockItem(${s.id})" style="background-color:#4f46e5;color:#fff;" class="px-2.5 py-1 rounded-lg text-[11px] font-bold cursor-pointer">ஒதுக்கு</button>
                    </div>
                  ` : `<span class="text-emerald-700 font-bold">✅ கிளைக்கு ஒதுக்கப்பட்டது</span>`}
                </td>
              </tr>
            `;
          }).join('');
    }

    window.allocateRetailStockItem = async function(stockId) {
      const brId = parseInt(document.getElementById(`hb_stk_br_${stockId}`)?.value) || 0;
      const rate = parseFloat(document.getElementById(`hb_stk_rate_${stockId}`)?.value) || 0;
      const mc = parseFloat(document.getElementById(`hb_stk_mc_${stockId}`)?.value) || 0;
      if (!brId || rate <= 0) return alert("கிளை மற்றும் விற்பனை கிராம் விலையை உள்ளிடவும்.");

      const res = await fetch('/api/hq/bullion/allocate-retail-stock', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ stock_id: stockId, allocated_branch_id: brId, selling_rate_per_gram: rate, making_charge_inr: mc })
      });
      const out = await res.json();
      alert(res.ok ? out.message : ("❌ " + out.detail));
      if (res.ok) await window.loadHqBullionHubData();
    };

    // switchTab உடன் 'bullionHubTab'-ஐ முழுமையாக இணைத்தல்
    const ALL_TABS_V2 = ['counterTab', 'hqApprovalTab', 'adminPanelTab', 'internalAuditTab', 'misTab', 'bullionHubTab'];
    const prevSwitchTabV2 = window.switchTab;

    window.switchTab = function(tabId) {
      buildBullionTopTabAndPage();
      ALL_TABS_V2.forEach(id => {
        const el = document.getElementById(id);
        if (!el) return;
        if (id === tabId) {
          el.classList.remove('hidden');
          el.style.setProperty('display', 'block', 'important');
        } else {
          el.classList.add('hidden');
          el.style.setProperty('display', 'none', 'important');
        }
      });

      if (typeof prevSwitchTabV2 === 'function' && tabId !== 'bullionHubTab') {
        prevSwitchTabV2.apply(this, arguments);
        // prevSwitchTabV2 bullionHubTab-ஐ அறியாமல் விடாமல் மீண்டும் உறுதி செய்தல்
        const bEl = document.getElementById('bullionHubTab');
        if (bEl) {
          bEl.classList.add('hidden');
          bEl.style.setProperty('display', 'none', 'important');
        }
      }

      const navBox = document.getElementById('navButtonsContainer');
      if (navBox) {
        navBox.querySelectorAll('button').forEach(btn => {
          const isMatched = (btn.id === `btn_${tabId}`);
          if (btn.id && btn.id.startsWith('btn_')) {
            btn.className = isMatched
              ? 'px-3.5 py-1.5 text-xs font-black rounded-xl brand-gradient-gold-btn border border-yellow-400 shadow cursor-pointer'
              : 'px-3.5 py-1.5 text-xs font-bold rounded-xl bg-purple-900 bg-opacity-40 text-purple-100 hover:bg-opacity-60 border border-purple-400 cursor-pointer';
          }
        });
      }

      if (tabId === 'bullionHubTab') {
        window.loadHqBullionHubData();
      }
    };

    setInterval(buildBullionTopTabAndPage, 900);
    setTimeout(buildBullionTopTabAndPage, 400);
  })();

// ===== Extracted from index.html (Lines 17558 - 18171) =====
  (function initEnterpriseCrmSystem() {
    if (window._enterpriseCrmReady) return;
    window._enterpriseCrmReady = true;

    let activeTelecallerLead = null;
    let parsedExcelLeads = [];

    function getCrmPerms() {
      const u = window.currentUser || JSON.parse(localStorage.getItem('gold_app_user') || 'null');
      const p = u?.permissions || {};
      const upload = Boolean(p.can_crm_upload === true);
      const tele = Boolean(p.can_crm_telecaller === true);
      const branch = Boolean(p.can_crm_branch === true);
      const showTopTab = Boolean(upload || tele);
      return { u, upload, tele, branch, showTopTab };
    }

    function ensureCrmTabAndFloatingWidget() {
      const mainDash = document.getElementById('mainDashboard');
      const navBox = document.getElementById('navButtonsContainer');
      if (!mainDash || !navBox) return;

      const cp = getCrmPerms();

      // 1. மேல் பட்டையில் '🎯 CRM மையம்' டேப் (Upload / Admin அல்லது Telecaller உரிமை உள்ளவர்களுக்கு)
      let navBtn = document.getElementById('btn_crmHubTab');
      if (!cp.showTopTab) {
        if (navBtn) navBtn.remove();
        const pg = document.getElementById('crmHubTab');
        if (pg) pg.classList.add('hidden');
      } else {
        if (!navBtn) {
          navBtn = document.createElement('button');
          navBtn.type = 'button';
          navBtn.id = 'btn_crmHubTab';
          navBtn.innerHTML = '🎯 CRM மையம்';
          navBtn.className = 'px-3.5 py-1.5 text-xs font-bold rounded-xl bg-purple-900 bg-opacity-40 text-purple-100 hover:bg-opacity-60 border border-purple-400 cursor-pointer';
          navBtn.onclick = () => window.switchTab('crmHubTab');
          navBox.appendChild(navBtn);
        }

        if (!document.getElementById('crmHubTab')) {
          const sec = document.createElement('div');
          sec.id = 'crmHubTab';
          sec.className = 'hidden space-y-5';
          sec.innerHTML = `
            <div class="bg-white p-5 rounded-3xl shadow-sm border-2 border-rose-400 space-y-4">
              <div class="flex flex-wrap justify-between items-center gap-2 border-b border-rose-100 pb-3">
                <div>
                  <h2 class="text-base font-extrabold text-brand-violet">🎯 வாடிக்கையாளர் CRM & டெலிகாலிங் மையம்</h2>
                  <p class="text-[11px] text-slate-500">மொத்த எக்ஸல் பதிவேற்றம் ➔ 1-by-1 Shared Queue டெலிகாலிங் ➔ கிளை ஒதுக்கீடு ➔ அட்மின் கண்காணிப்பு</p>
                </div>
                <button type="button" onclick="window.loadCrmAdminDashboard()" class="px-4 py-1.5 bg-purple-100 text-brand-violet rounded-xl text-xs font-black cursor-pointer">🔄 புதுப்பி</button>
              </div>

              <!-- உள் டேப்கள் -->
              <div class="flex flex-wrap gap-2 border-b border-slate-200 pb-2 text-xs">
                <button type="button" id="crmSubBtn_TELE" onclick="window.switchCrmSubTab('TELE')" class="px-4 py-2 rounded-xl font-black cursor-pointer">📞 1. டெலிகாலர் 1-by-1 & நேரடி கால்</button>
                <button type="button" id="crmSubBtn_UPLOAD" onclick="window.switchCrmSubTab('UPLOAD')" class="px-4 py-2 rounded-xl font-bold cursor-pointer">📤 2. மொத்த எக்ஸல் அப்லோடு (Bulk Upload)</button>
                <button type="button" id="crmSubBtn_ADMIN" onclick="window.switchCrmSubTab('ADMIN')" class="px-4 py-2 rounded-xl font-bold cursor-pointer">📊 3. அட்மின் கண்காணிப்பு & அறிக்கை</button>
              </div>

              <!-- ==================== 1. டெலிகாலர் 1-by-1 & நேரடி கால் ==================== -->
              <div id="crmSub_TELE" class="hidden space-y-4 text-xs">
                <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
                  <!-- இடது: 1-by-1 Shared Queue Dialer -->
                  <div class="bg-purple-50/80 p-4 rounded-2xl border-2 border-brand-violet space-y-3">
                    <div class="flex justify-between items-center">
                      <span class="font-black text-brand-violet text-sm">📞 1-by-1 அடுத்த அழைப்பு (Shared Queue)</span>
                      <button type="button" onclick="window.fetchNextTelecallerLead()" style="background-color:#723a91;color:#fff;" class="px-4 py-2 rounded-xl font-black shadow cursor-pointer">▶ அடுத்த எண் எடு (Next Lead)</button>
                    </div>

                    <div id="telecallerActiveCard" class="bg-white p-4 rounded-2xl border border-purple-200 space-y-3">
                      <p class="text-slate-500 text-center py-4 font-bold">மேலே உள்ள <b>"▶ அடுத்த எண் எடு"</b> பொத்தானை அழுத்தினால் அடுத்த வாடிக்கையாளர் விவரம் வரும்.</p>
                    </div>
                  </div>

                  <!-- வலது: நேரடியாக வரும் கால் பதிவு (Inbound Call -> கிளைக்கு ஒதுக்குதல்) -->
                  <div class="bg-amber-50/80 p-4 rounded-2xl border-2 border-amber-400 space-y-3">
                    <div class="font-black text-amber-950 text-sm">📲 நேரடி உள்வரும் கால் பதிவு (Inbound Call ➔ கிளைக்கு அனுப்புக)</div>
                    <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                      <input type="text" id="inb_cust_name" placeholder="வாடிக்கையாளர் பெயர் *" class="border p-2 rounded-xl bg-white font-bold">
                      <input type="tel" id="inb_cust_mob" maxlength="10" placeholder="10 இலக்க மொபைல் எண் *" class="border p-2 rounded-xl bg-white font-mono font-bold">
                      <input type="text" id="inb_cust_area" placeholder="ஊர் / பகுதி" class="border p-2 rounded-xl bg-white">
                      <select id="inb_cust_prod" class="border p-2 rounded-xl bg-white font-bold text-brand-violet">
                        <option value="GOLD_LOAN">Gold Loan (நகைக் கடன்)</option>
                        <option value="GOLD_PURCHASE">Old Gold Sale (பழைய நகை விற்பனை)</option>
                        <option value="GSS">Gold Savings Scheme (தங்கச் சேமிப்பு)</option>
                        <option value="TAKEOVER">Loan Takeover (கடன் மாற்றம்)</option>
                        <option value="RETAIL_SALES">New Jewelry (புதிய நகை வாங்குதல்)</option>
                      </select>
                      <select id="inb_cust_branch" class="border-2 border-emerald-400 p-2 rounded-xl bg-white font-bold text-emerald-900 sm:col-span-2"></select>
                      <textarea id="inb_cust_notes" rows="2" placeholder="வாடிக்கையாளர் பேசிய முழு விவரம் *" class="border p-2 rounded-xl bg-white sm:col-span-2"></textarea>
                    </div>
                    <button type="button" onclick="window.submitInboundLeadToBranch()" style="background-color:#059669;color:#fff;" class="w-full py-2.5 rounded-xl font-black shadow cursor-pointer">
                      🚀 பதிவு செய்து குறிப்பிட்ட கிளைக்கு அனுப்பு
                    </button>
                  </div>
                </div>
              </div>

              <!-- ==================== 2. மொத்த எக்ஸல் அப்லோடு (BULK UPLOAD) ==================== -->
              <div id="crmSub_UPLOAD" class="hidden space-y-4 text-xs">
                <div class="bg-indigo-50/80 p-4 rounded-2xl border-2 border-indigo-300 space-y-3">
                  <div class="flex flex-wrap justify-between items-center gap-2">
                    <div class="font-black text-indigo-950 text-sm">📤 எக்ஸல் / CSV மூலம் வாடிக்கையாளர் எண்களை மொத்தமாகப் பதிவேற்றுதல்</div>
                    <button type="button" onclick="window.downloadSampleCrmExcel()" class="px-3 py-1.5 bg-white border border-indigo-400 text-indigo-900 rounded-xl font-bold cursor-pointer">📥 மாதிரி Excel பதிவிறக்கு</button>
                  </div>
                  <p class="text-[11px] text-slate-600">எக்ஸல் கோப்பில் <b>Name, Mobile, Area, Source, Product, Remarks</b> என்ற நெடுவரிசைகள் இருக்கலாம். பதிவேற்றியவுடன் இவை பொது வரிசையில் (Shared Queue) சேர்ந்து, டெலிகாலர்கள் 1-by-1 பேசும்போது வரிசையாக வரும்.</p>
                  <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    <input type="text" id="crm_batch_tag" placeholder="பேட்ச் பெயர் (எ.கா: FB-Nov2026)" class="border p-2 rounded-xl bg-white font-bold">
                    <input type="file" id="crm_excel_file" accept=".xlsx,.xls,.csv" onchange="window.handleCrmExcelSelect(event)" class="border p-2 rounded-xl bg-white">
                    <button type="button" onclick="window.uploadParsedCrmLeads()" style="background-color:#4f46e5;color:#fff;" class="py-2 px-4 rounded-xl font-black shadow cursor-pointer">⬆️ மொத்தமாக அப்லோடு செய்</button>
                  </div>
                  <div id="crmExcelPreviewBox" class="text-[11px] font-bold text-emerald-800"></div>
                </div>
              </div>

              <!-- ==================== 3. அட்மின் கண்காணிப்பு டேஷ்போர்டு ==================== -->
              <div id="crmSub_ADMIN" class="hidden space-y-4 text-xs">
                <div class="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
                  <div class="p-3 rounded-2xl bg-purple-50 border border-purple-300">
                    <span class="text-purple-900 block font-bold text-[10.5px]">மொத்த லீடுகள்:</span>
                    <b id="crm_kpi_total" class="text-lg font-black text-brand-violet">0</b>
                  </div>
                  <div class="p-3 rounded-2xl bg-amber-50 border border-amber-300">
                    <span class="text-amber-900 block font-bold text-[10.5px]">டெலிகாலர் வரிசையில்:</span>
                    <b id="crm_kpi_queue" class="text-lg font-black text-amber-900">0</b>
                  </div>
                  <div class="p-3 rounded-2xl bg-rose-50 border border-rose-300">
                    <span class="text-rose-900 block font-bold text-[10.5px]">கிளைகளில் நிலுவை:</span>
                    <b id="crm_kpi_branch" class="text-lg font-black text-rose-700">0</b>
                  </div>
                  <div class="p-3 rounded-2xl bg-emerald-50 border border-emerald-300">
                    <span class="text-emerald-900 block font-bold text-[10.5px]">பிசினஸாக மாறியவை:</span>
                    <b id="crm_kpi_conv" class="text-lg font-black text-emerald-700">0</b>
                  </div>
                  <div class="p-3 rounded-2xl bg-indigo-50 border border-indigo-300">
                    <span class="text-indigo-900 block font-bold text-[10.5px]">Conversion விகிதம்:</span>
                    <b id="crm_kpi_rate" class="text-lg font-black text-indigo-900">0%</b>
                  </div>
                </div>

                <div class="overflow-x-auto border-2 border-purple-100 rounded-2xl max-h-96 overflow-y-auto">
                  <table class="w-full text-left text-xs">
                    <thead class="bg-purple-100 text-brand-violet sticky top-0">
                      <tr>
                        <th class="p-2.5">Lead ID</th>
                        <th class="p-2.5">வாடிக்கையாளர் & மொபைல்</th>
                        <th class="p-2.5">புராடக்ட்</th>
                        <th class="p-2.5">நிலை (Stage)</th>
                        <th class="p-2.5">ஒதுக்கப்பட்ட கிளை</th>
                        <th class="p-2.5">பிசினஸ் எண் / காரணம்</th>
                      </tr>
                    </thead>
                    <tbody id="crmAdminLeadsTbody" class="divide-y divide-purple-100"></tbody>
                  </table>
                </div>
              </div>

            </div>
          `;
          const refTab = document.getElementById('bullionHubTab') || document.getElementById('misTab') || mainDash.lastElementChild;
          if (refTab && refTab.parentElement) refTab.parentElement.appendChild(sec);
          else mainDash.appendChild(sec);
        }

        // உரிமைகளுக்கு ஏற்ப உள் டேப்களைக் காட்டுதல்
        const btnTele = document.getElementById('crmSubBtn_TELE');
        const btnUp = document.getElementById('crmSubBtn_UPLOAD');
        const btnAdm = document.getElementById('crmSubBtn_ADMIN');
        if (btnTele) btnTele.style.display = cp.tele ? '' : 'none';
        if (btnUp) btnUp.style.display = cp.upload ? '' : 'none';
        if (btnAdm) btnAdm.style.display = cp.upload ? '' : 'none';

        if (!window._crmDefaultSubSet) {
          window._crmDefaultSubSet = true;
          window.switchCrmSubTab(cp.tele ? 'TELE' : 'UPLOAD');
        }
      }

      // 2. கிளையில் மிதந்து துடித்துக் கொண்டிருக்கும் சாரளப் பொத்தான் (Branch Pulsing Floating Button)
      let fltBtn = document.getElementById('btnFloatingBranchCrmPulse');
      if (!cp.branch) {
        if (fltBtn) fltBtn.remove();
      } else if (!fltBtn) {
        fltBtn = document.createElement('button');
        fltBtn.type = 'button';
        fltBtn.id = 'btnFloatingBranchCrmPulse';
        fltBtn.innerHTML = '🎯 கிளை லீடுகள் (0)';
        fltBtn.style.cssText = 'position:fixed; bottom:115px; right:18px; z-index:9999; background:linear-gradient(135deg,#dc2626,#991b1b); color:#fff; border:2px solid #f7dc7c; padding:10px 16px; border-radius:999px; font-size:12px; font-weight:900; cursor:pointer; box-shadow:0 6px 20px rgba(0,0,0,0.35);';
        fltBtn.onclick = () => window.openBranchCrmModal();
        document.body.appendChild(fltBtn);
        window.pollBranchCrmLeadCount();
      }
    }

    window.switchCrmSubTab = function(key) {
      ['TELE', 'UPLOAD', 'ADMIN'].forEach(k => {
        const el = document.getElementById(`crmSub_${k}`);
        const btn = document.getElementById(`crmSubBtn_${k}`);
        if (el) el.classList.toggle('hidden', k !== key);
        if (btn) {
          btn.className = (k === key)
            ? 'px-4 py-2 rounded-xl brand-gradient-gold-btn border border-yellow-500 font-black cursor-pointer shadow'
            : 'px-4 py-2 rounded-xl bg-purple-100 text-brand-violet border border-purple-200 font-bold cursor-pointer';
        }
      });
      if (key === 'ADMIN') window.loadCrmAdminDashboard();
      populateCrmBranchDropdowns();
    };

    async function populateCrmBranchDropdowns() {
      if (!Array.isArray(branchesCache) || branchesCache.length === 0) {
        try {
          const r = await fetch('/api/admin/branches');
          const d = await r.json();
          branchesCache = d.data || [];
        } catch (e) {}
      }
      const opts = `<option value="">-- கிளை தேர்வு செய்க --</option>` +
        (branchesCache || []).map(b => `<option value="${b.id}">${b.branch_name} (${b.branch_code})</option>`).join('');
      ['inb_cust_branch', 'br_crm_new_branch', 'tele_assign_branch'].forEach(id => {
        const el = document.getElementById(id);
        if (el && el.options.length <= 1) el.innerHTML = opts;
      });
    }

    // 1-by-1 Next Lead எடுத்தல்
    window.fetchNextTelecallerLead = async function() {
      const u = getCrmPerms().u;
      if (!u) return;
      await populateCrmBranchDropdowns();

      const res = await fetch('/api/crm/telecaller/next-lead', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ telecaller_id: u.id })
      });
      const out = await res.json();
      const card = document.getElementById('telecallerActiveCard');
      if (!card) return;

      if (out.status === 'empty' || !out.lead) {
        activeTelecallerLead = null;
        card.innerHTML = `<p class="text-emerald-700 font-black text-center py-4">${out.message || 'அனைத்து எண்களும் முடிந்துவிட்டன!'}</p>`;
        return;
      }

      activeTelecallerLead = out.lead;
      const ld = out.lead;
      const brOpts = `<option value="">-- கிளை தேர்வு செய்க --</option>` +
        (branchesCache || []).map(b => `<option value="${b.id}">${b.branch_name} (${b.branch_code})</option>`).join('');

      card.innerHTML = `
        <div class="flex justify-between items-center border-b pb-2">
          <span class="px-2.5 py-0.5 bg-purple-100 text-brand-violet rounded font-mono font-black">${ld.lead_code}</span>
          <span class="px-2.5 py-0.5 bg-amber-100 text-amber-950 rounded font-bold text-[11px]">${ld.lead_source || 'MARKETING'}</span>
        </div>
        <div class="space-y-1">
          <div class="text-base font-black text-slate-900">${ld.customer_name}</div>
          <div class="flex items-center gap-3">
            <span class="text-lg font-mono font-black text-emerald-700">📞 ${ld.mobile}</span>
            <a href="tel:${ld.mobile}" class="px-3 py-1 bg-emerald-600 text-white rounded-xl font-black text-xs">Call Now</a>
          </div>
          <div class="text-[11px] text-slate-600">ஊர்: <b>${ld.area_or_city || '-'}</b> | முந்தைய குறிப்பு: <b>${ld.remarks || '-'}</b></div>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-2 border-t">
          <div>
            <label class="block font-bold text-slate-700 mb-1">1. அழைப்பு முடிவு (Outcome) *</label>
            <select id="tele_outcome" onchange="document.getElementById('tele_branch_wrap').classList.toggle('hidden', this.value!=='HOT_LEAD')" class="w-full border-2 border-purple-300 p-2 rounded-xl font-bold bg-white">
              <option value="HOT_LEAD">🔥 HOT LEAD (உடனே கிளைக்கு அனுப்பு)</option>
              <option value="FOLLOW_UP">⏰ FOLLOW UP (மீண்டும் அழைக்க)</option>
              <option value="NO_RESPONSE">📵 No Response / Switched Off</option>
              <option value="NOT_INTERESTED">❌ Not Interested</option>
            </select>
          </div>
          <div>
            <label class="block font-bold text-slate-700 mb-1">2. நமது புராடக்ட் (Product) *</label>
            <select id="tele_product" class="w-full border p-2 rounded-xl font-bold bg-white text-brand-violet">
              <option value="GOLD_LOAN" ${ld.product_interest==='GOLD_LOAN'?'selected':''}>Gold Loan (நகைக் கடன்)</option>
              <option value="GOLD_PURCHASE" ${ld.product_interest==='GOLD_PURCHASE'?'selected':''}>Old Gold Sale (பழைய நகை விற்பனை)</option>
              <option value="GSS" ${ld.product_interest==='GSS'?'selected':''}>Gold Savings (GSS)</option>
              <option value="TAKEOVER" ${ld.product_interest==='TAKEOVER'?'selected':''}>Loan Takeover</option>
              <option value="RETAIL_SALES" ${ld.product_interest==='RETAIL_SALES'?'selected':''}>New Jewelry (GS)</option>
            </select>
          </div>
          <div id="tele_branch_wrap" class="sm:col-span-2">
            <label class="block font-bold text-rose-700 mb-1">3. எந்தக் கிளைக்கு ஒதுக்க வேண்டும்? *</label>
            <select id="tele_assign_branch" class="w-full border-2 border-rose-400 p-2 rounded-xl font-bold bg-rose-50 text-rose-950">${brOpts}</select>
          </div>
          <div class="sm:col-span-2">
            <label class="block font-bold text-slate-700 mb-1">4. பேசிய விவரம் / குறிப்பு *</label>
            <input type="text" id="tele_notes" placeholder="வாடிக்கையாளர் கூறிய விவரம்..." class="w-full border p-2 rounded-xl bg-white">
          </div>
        </div>
        <button type="button" onclick="window.saveTelecallerAndLoadNext()" style="background-color:#059669;color:#fff;" class="w-full py-2.5 rounded-xl font-black shadow cursor-pointer">
          💾 அப்டேட் செய் & அடுத்த எண் எடு ➔
        </button>
      `;
    };

    window.saveTelecallerAndLoadNext = async function() {
      if (!activeTelecallerLead) return;
      const u = getCrmPerms().u;
      const outcome = document.getElementById('tele_outcome')?.value;
      const prod = document.getElementById('tele_product')?.value;
      const brId = parseInt(document.getElementById('tele_assign_branch')?.value) || 0;
      const notes = document.getElementById('tele_notes')?.value.trim() || '';

      if (outcome === 'HOT_LEAD' && !brId) return alert("Hot Lead-ஐ அனுப்ப வேண்டிய கிளையைத் தேர்வு செய்யவும்!");

      const res = await fetch('/api/crm/telecaller/update-call', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          lead_id: activeTelecallerLead.id,
          telecaller_id: u?.id || 1,
          outcome: outcome,
          product_interest: prod,
          assigned_branch_id: brId,
          notes: notes
        })
      });
      const out = await res.json();
      if (!res.ok) return alert("❌ " + (out.detail || "பிழை"));
      await window.fetchNextTelecallerLead();
    };

    // நேரடி உள்வரும் கால் பதிவு
    window.submitInboundLeadToBranch = async function() {
      const u = getCrmPerms().u;
      const name = document.getElementById('inb_cust_name')?.value.trim();
      const mob = document.getElementById('inb_cust_mob')?.value.trim();
      const area = document.getElementById('inb_cust_area')?.value.trim();
      const prod = document.getElementById('inb_cust_prod')?.value;
      const brId = parseInt(document.getElementById('inb_cust_branch')?.value) || 0;
      const notes = document.getElementById('inb_cust_notes')?.value.trim();

      if (!name || mob.length !== 10 || !brId) return alert("பெயர், 10 இலக்க மொபைல் எண் மற்றும் கிளையை உள்ளிடவும்.");

      const res = await fetch('/api/crm/create-and-assign', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          customer_name: name, mobile: mob, area_or_city: area,
          lead_source: 'INBOUND_CALL', product_interest: prod,
          assigned_branch_id: brId, notes: notes, staff_id: u?.id || 1
        })
      });
      const out = await res.json();
      alert(res.ok ? out.message : ("❌ " + out.detail));
      if (res.ok) {
        document.getElementById('inb_cust_name').value = '';
        document.getElementById('inb_cust_mob').value = '';
        document.getElementById('inb_cust_notes').value = '';
      }
    };

    // Excel / CSV கையாளுதல்
    window.downloadSampleCrmExcel = function() {
      const csv = "Name,Mobile,Area,Source,Product,Remarks\nரமேஷ் குமார்,9876543210,நாகர்கோவில்,FACEBOOK,GOLD_LOAN,50 கிராம் நகைக் கடன் தேவை\nகவிதா,9876543211,மணக்குடி,PAMPHLET,GOLD_PURCHASE,பழைய நகை விற்க விருப்பம்\n";
      const blob = new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8;" });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = "Muthusise_CRM_Sample.csv";
      a.click();
    };

    window.handleCrmExcelSelect = function(evt) {
      const file = evt.target.files?.[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = function(e) {
        const wb = XLSX.read(e.target.result, { type: 'binary' });
        const ws = wb.Sheets[wb.SheetNames[0]];
        const rows = XLSX.utils.sheet_to_json(ws);
        parsedExcelLeads = rows.map(r => ({
          customer_name: r.Name || r.name || r['பெயர்'] || 'வாடிக்கையாளர்',
          mobile: String(r.Mobile || r.mobile || r.Phone || r['மொபைல்'] || ''),
          area_or_city: r.Area || r.City || r['ஊர்'] || '',
          lead_source: r.Source || 'MARKETING',
          product_interest: r.Product || 'GOLD_LOAN',
          remarks: r.Remarks || r.Notes || ''
        }));
        const box = document.getElementById('crmExcelPreviewBox');
        if (box) box.innerText = `✅ கோப்பிலிருந்து ${parsedExcelLeads.length} வாடிக்கையாளர் எண்கள் படிக்கப்பட்டுள்ளன. "மொத்தமாக அப்லோடு செய்" அழுத்தவும்.`;
      };
      reader.readAsBinaryString(file);
    };

    window.uploadParsedCrmLeads = async function() {
      if (parsedExcelLeads.length === 0) return alert("முதலில் Excel / CSV கோப்பைத் தேர்வு செய்யவும்.");
      const u = getCrmPerms().u;
      const tag = document.getElementById('crm_batch_tag')?.value.trim() || '';
      const res = await fetch('/api/crm/bulk-upload', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ leads: parsedExcelLeads, batch_tag: tag, staff_id: u?.id || 1 })
      });
      const out = await res.json();
      alert(res.ok ? out.message : ("❌ " + out.detail));
      if (res.ok) {
        parsedExcelLeads = [];
        document.getElementById('crm_excel_file').value = '';
        document.getElementById('crmExcelPreviewBox').innerText = '';
      }
    };

    // அட்மின் CRM டேஷ்போர்டு
    window.loadCrmAdminDashboard = async function() {
      try {
        const res = await fetch('/api/crm/admin/overview?t=' + Date.now());
        const out = await res.json();
        const k = out.kpis || {};
        document.getElementById('crm_kpi_total').innerText = k.total_leads || 0;
        document.getElementById('crm_kpi_queue').innerText = k.in_telecaller_queue || 0;
        document.getElementById('crm_kpi_branch').innerText = k.pending_at_branches || 0;
        document.getElementById('crm_kpi_conv').innerText = k.converted_business || 0;
        document.getElementById('crm_kpi_rate').innerText = `${k.conversion_rate_pct || 0}%`;

        const tbody = document.getElementById('crmAdminLeadsTbody');
        if (tbody) {
          const list = out.recent_leads || [];
          tbody.innerHTML = list.length === 0
            ? `<tr><td colspan="6" class="p-4 text-center text-slate-400">லீடுகள் இல்லை</td></tr>`
            : list.map(l => `
                <tr>
                  <td class="p-2.5 font-mono font-bold text-brand-violet">${l.lead_code}</td>
                  <td class="p-2.5"><b>${l.customer_name}</b><br><span class="font-mono text-[11px]">${l.mobile}</span></td>
                  <td class="p-2.5 font-bold">${l.product_interest}</td>
                  <td class="p-2.5"><span class="px-2 py-0.5 rounded font-bold text-[10px] ${l.lead_stage==='CONVERTED'?'bg-emerald-100 text-emerald-900':(l.lead_stage==='ASSIGNED_TO_BRANCH'?'bg-rose-100 text-rose-900':'bg-slate-100 text-slate-800')}">${l.lead_stage}</span></td>
                  <td class="p-2.5 font-bold text-indigo-900">${l.assigned_branch_name || '-'}</td>
                  <td class="p-2.5 text-[11px]">${l.lead_stage==='CONVERTED' ? `<b class="text-emerald-700">✅ ${l.converted_business_type} #${l.converted_ref_no}</b>` : (l.branch_remarks || l.telecaller_notes || '-')}</td>
                </tr>
              `).join('');
        }
      } catch (e) {}
    };

    // கிளை மிதக்கும் சாரளம் (Pulsing Floating Window)
    window.pollBranchCrmLeadCount = async function() {
      const cp = getCrmPerms();
      if (!cp.branch || !cp.u?.branch_id) return;
      try {
        const res = await fetch(`/api/crm/branch/${cp.u.branch_id}/leads?t=` + Date.now());
        const out = await res.json();
        const cnt = out.pending_count || 0;
        const btn = document.getElementById('btnFloatingBranchCrmPulse');
        if (btn) {
          btn.innerHTML = `🎯 கிளை லீடுகள் (${cnt})`;
          if (cnt > 0) btn.classList.add('crm-pulsing-alert');
          else btn.classList.remove('crm-pulsing-alert');
        }
      } catch (e) {}
    };

    window.openBranchCrmModal = async function() {
      const m = document.getElementById('branchCrmFloatingModal');
      if (!m) return;
      m.classList.remove('hidden');
      m.style.display = 'flex';
      await populateCrmBranchDropdowns();
      await window.loadBranchCrmLeads();
    };

    window.closeBranchCrmModal = function() {
      const m = document.getElementById('branchCrmFloatingModal');
      if (m) { m.classList.add('hidden'); m.style.display = 'none'; }
    };

    window.loadBranchCrmLeads = async function() {
      const u = getCrmPerms().u;
      if (!u?.branch_id) return;
      const res = await fetch(`/api/crm/branch/${u.branch_id}/leads?t=` + Date.now());
      const out = await res.json();
      const box = document.getElementById('branchCrmLeadsListBox');
      if (!box) return;

      const leads = out.leads || [];
      box.innerHTML = leads.length === 0
        ? `<p class="text-center text-slate-400 py-4">இந்தக் கிளைக்கு இன்னும் லீடுகள் ஒதுக்கப்படவில்லை.</p>`
        : leads.map(l => {
            const isPending = l.lead_stage === 'ASSIGNED_TO_BRANCH';
            return `
              <div class="p-3.5 rounded-2xl border-2 ${isPending ? 'bg-rose-50/70 border-rose-400' : 'bg-slate-50 border-slate-200'} space-y-2">
                <div class="flex flex-wrap justify-between items-center gap-2">
                  <div>
                    <span class="font-mono font-black text-brand-violet">${l.lead_code}</span> —
                    <b class="text-sm text-slate-900">${l.customer_name}</b>
                    <a href="tel:${l.mobile}" class="ml-2 px-2.5 py-0.5 bg-emerald-600 text-white rounded-lg font-mono font-bold">📞 ${l.mobile}</a>
                  </div>
                  <span class="px-2.5 py-0.5 rounded font-black text-[10px] ${isPending ? 'bg-rose-600 text-white' : 'bg-emerald-100 text-emerald-900'}">${l.product_interest} | ${l.lead_stage}</span>
                </div>
                <div class="text-[11px] text-slate-700">டெலிகாலர் குறிப்பு: <b>${l.telecaller_notes || '-'}</b></div>

                ${isPending ? `
                  <div class="grid grid-cols-1 sm:grid-cols-4 gap-2 pt-2 border-t border-rose-200">
                    <select id="br_act_${l.id}" onchange="document.getElementById('br_conv_fields_${l.id}').classList.toggle('hidden', this.value!=='CONVERTED')" class="border p-2 rounded-xl bg-white font-bold">
                      <option value="CONVERTED">✅ பிசினஸ் முடிந்தது (Converted)</option>
                      <option value="NOT_CONVERTED">❌ பிசினஸ் ஆகவில்லை (Reason)</option>
                    </select>
                    <div id="br_conv_fields_${l.id}" class="flex gap-1 sm:col-span-2">
                      <select id="br_btype_${l.id}" class="w-1/3 border p-2 rounded-xl bg-white font-bold">
                        <option value="GL">GL</option>
                        <option value="GP">GP</option>
                        <option value="GSS">GSS</option>
                        <option value="GS">GS</option>
                        <option value="TAKEOVER">Takeover</option>
                      </select>
                      <input type="text" id="br_refno_${l.id}" placeholder="ரசீது / கடன் எண் (Ref No) *" class="w-2/3 border-2 border-emerald-400 p-2 rounded-xl bg-white font-mono font-bold">
                    </div>
                    <input type="text" id="br_rem_${l.id}" placeholder="காரணம் / குறிப்பு..." class="border p-2 rounded-xl bg-white">
                    <button type="button" onclick="window.submitBranchLeadOutcome(${l.id})" style="background-color:#059669;color:#fff;" class="py-2 px-3 rounded-xl font-black cursor-pointer sm:col-span-4">💾 நிலையை அப்டேட் செய்</button>
                  </div>
                ` : `<div class="text-[11px] font-bold text-emerald-800">${l.lead_stage==='CONVERTED' ? `✅ பிசினஸ் எண்: ${l.converted_business_type} #${l.converted_ref_no} (${l.branch_remarks || ''})` : `❌ காரணம்: ${l.branch_remarks || '-'}`}</div>`}
              </div>
            `;
          }).join('');
      window.pollBranchCrmLeadCount();
    };

    window.submitBranchLeadOutcome = async function(leadId) {
      const u = getCrmPerms().u;
      const act = document.getElementById(`br_act_${leadId}`)?.value;
      const btype = document.getElementById(`br_btype_${leadId}`)?.value;
      const refno = document.getElementById(`br_refno_${leadId}`)?.value.trim() || '';
      const rem = document.getElementById(`br_rem_${leadId}`)?.value.trim() || '';

      const res = await fetch('/api/crm/branch/update-outcome', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          lead_id: leadId, staff_id: u?.id || 1, branch_id: u?.branch_id || 0,
          action: act, converted_business_type: btype, converted_ref_no: refno, remarks: rem
        })
      });
      const out = await res.json();
      alert(res.ok ? out.message : ("❌ " + (out.detail || "பிழை")));
      if (res.ok) await window.loadBranchCrmLeads();
    };

    window.submitBranchDirectLead = async function() {
      const u = getCrmPerms().u;
      const name = document.getElementById('br_crm_new_name')?.value.trim();
      const mob = document.getElementById('br_crm_new_mob')?.value.trim();
      const prod = document.getElementById('br_crm_new_prod')?.value;
      const brId = parseInt(document.getElementById('br_crm_new_branch')?.value) || 0;
      const notes = document.getElementById('br_crm_new_notes')?.value.trim();

      if (!name || mob.length !== 10 || !brId) return alert("பெயர், 10 இலக்க மொபைல் எண் மற்றும் கிளையை உள்ளிடவும்.");

      const res = await fetch('/api/crm/create-and-assign', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          customer_name: name, mobile: mob, lead_source: 'BRANCH_REFERRAL',
          product_interest: prod, assigned_branch_id: brId, notes: notes, staff_id: u?.id || 1
        })
      });
      const out = await res.json();
      alert(res.ok ? out.message : ("❌ " + out.detail));
      if (res.ok) {
        document.getElementById('br_crm_new_name').value = '';
        document.getElementById('br_crm_new_mob').value = '';
        document.getElementById('br_crm_new_notes').value = '';
        await window.loadBranchCrmLeads();
      }
    };

    // switchTab உடன் 'crmHubTab'-ஐ இணைத்தல்
    const prevSwitchForCrm = window.switchTab;
    window.switchTab = function(tabId) {
      ensureCrmTabAndFloatingWidget();
      const crmEl = document.getElementById('crmHubTab');
      if (crmEl) {
        if (tabId === 'crmHubTab') {
          ['counterTab', 'hqApprovalTab', 'adminPanelTab', 'internalAuditTab', 'misTab', 'bullionHubTab'].forEach(id => {
            const el = document.getElementById(id);
            if (el) { el.classList.add('hidden'); el.style.setProperty('display', 'none', 'important'); }
          });
          crmEl.classList.remove('hidden');
          crmEl.style.setProperty('display', 'block', 'important');
          populateCrmBranchDropdowns();
          window.loadCrmAdminDashboard();
        } else {
          crmEl.classList.add('hidden');
          crmEl.style.setProperty('display', 'none', 'important');
          if (typeof prevSwitchForCrm === 'function') prevSwitchForCrm.apply(this, arguments);
        }
      } else if (typeof prevSwitchForCrm === 'function') {
        prevSwitchForCrm.apply(this, arguments);
      }

      const navBox = document.getElementById('navButtonsContainer');
      if (navBox) {
        navBox.querySelectorAll('button').forEach(btn => {
          if (btn.id && btn.id.startsWith('btn_')) {
            const active = (btn.id === `btn_${tabId}`);
            btn.className = active
              ? 'px-3.5 py-1.5 text-xs font-black rounded-xl brand-gradient-gold-btn border border-yellow-400 shadow cursor-pointer'
              : 'px-3.5 py-1.5 text-xs font-bold rounded-xl bg-purple-900 bg-opacity-40 text-purple-100 hover:bg-opacity-60 border border-purple-400 cursor-pointer';
          }
        });
      }
    };

    setInterval(ensureCrmTabAndFloatingWidget, 1000);
    setInterval(window.pollBranchCrmLeadCount, 12000); // ஒவ்வொரு 12 வினாடிக்கும் கிளைக்குப் புதிய லீடு வந்ததா எனச் சரிபார்க்கும்
    setTimeout(ensureCrmTabAndFloatingWidget, 400);
  })();

// ===== Extracted from index.html (Lines 18206 - 19047) =====
  (function initEnterpriseBranchAuditV2() {
    if (window._enterpriseBranchAuditV2Ready) return;
    window._enterpriseBranchAuditV2Ready = true;

    const DENOMS = [500, 200, 100, 50, 20, 10, 5, 1];
    const REGISTERS_LIST = [
      "i) Key Movement", "ii) Staff Movement", "iii) Attendance", "iv) Cash Book",
      "v) Packet Movement", "vi) Customer Visit", "vii) GL Ornament Remark",
      "viii) Acknowledgement", "ix) Stock", "x) Daily Diary", "xi) RD Register"
    ];
    const FILES_LIST = [
      "i) KYC", "ii) Pledge Form", "iii) Pledge Closing Doc.", "iv) GP",
      "v) Customer Req. Letter", "vi) RD Bond", "vii) RD Bond Return", "viii) Asset", "ix) Audit"
    ];
    const TOOLS_LIST = [
      "Salt Water", "Testing Stone", "Cleaning Wax", "Heating Gun", "Gun Gas", "Coconut Oil"
    ];

    let activeAuditSession = null;
    let sysDenomCache = {};
    let workspaceCache = { gl_packets: [], gp_packets: [], period_transactions: [], period_kycs: [], branch_staffs: [] };

    function getUserObj() {
      return window.currentUser || JSON.parse(localStorage.getItem('gold_app_user') || 'null');
    }

    function getAuditPerms() {
      const u = getUserObj();
      const p = u?.permissions || {};
      const legacy = Boolean(p.can_audit_documents === true);
      const docHub = Boolean(p.can_audit_doc_hub === true || legacy);
      const branchForm = Boolean(p.can_audit_branch_form === true || legacy);
      const hqMonitor = Boolean(p.can_audit_hq_monitor === true || legacy);
      const mainTab = Boolean(p.can_view_internal_audit_tab === true || docHub || branchForm || hqMonitor);
      return { u, mainTab, docHub, branchForm, hqMonitor };
    }

    // 1. Internal Audit டேப் மற்றும் அதன் 3 உள்-டேப்களை அனுமதிக்கு ஏற்ப அமைத்தல்
    function syncInternalAuditTabsAndPerms() {
      const ap = getAuditPerms();
      const topNavBtn = document.getElementById('btn_internalAuditTab') ||
        Array.from(document.querySelectorAll('#navButtonsContainer button')).find(b => b.textContent.includes('Internal Audit'));

      if (topNavBtn) {
        topNavBtn.style.display = ap.mainTab ? '' : 'none';
      }

      const auditTab = document.getElementById('internalAuditTab');
      if (!auditTab) return;

      if (!document.getElementById('iaSubTabsBar')) {
        const existingChildren = Array.from(auditTab.children);
        const docHubWrap = document.createElement('div');
        docHubWrap.id = 'iaSec_DOC_HUB';
        docHubWrap.className = 'space-y-4';
        existingChildren.forEach(ch => docHubWrap.appendChild(ch));

        const bar = document.createElement('div');
        bar.id = 'iaSubTabsBar';
        bar.className = 'flex flex-wrap gap-2 bg-white p-3 rounded-2xl border-2 border-purple-200 shadow-xs text-xs';
        bar.innerHTML = `
          <button type="button" id="iaTabBtn_DOC" onclick="window.switchInternalAuditSubTab('DOC')" class="px-4 py-2 rounded-xl font-black cursor-pointer">📄 1. ஆவணச் சரிபார்ப்பு மையம் (Document Audit)</button>
          <button type="button" id="iaTabBtn_BRANCH" onclick="window.switchInternalAuditSubTab('BRANCH')" class="px-4 py-2 rounded-xl font-bold cursor-pointer">📋 2. கிளை தணிக்கை (Branch Audit Form)</button>
          <button type="button" id="iaTabBtn_MONITOR" onclick="window.switchInternalAuditSubTab('MONITOR')" class="px-4 py-2 rounded-xl font-bold cursor-pointer">🛡️ 3. கிளை அகத்தணிக்கை கண்காணிப்பு & HQ Approve மையம்</button>
        `;

        const branchAuditSec = document.createElement('div');
        branchAuditSec.id = 'iaSec_BRANCH_AUDIT';
        branchAuditSec.className = 'hidden space-y-4 text-xs';
        branchAuditSec.innerHTML = buildBranchAuditFormHtml();

        const hqMonitorSec = document.createElement('div');
        hqMonitorSec.id = 'iaSec_HQ_MONITOR';
        hqMonitorSec.className = 'hidden space-y-4 text-xs';
        hqMonitorSec.innerHTML = buildHqAuditMonitorHtml();

        auditTab.appendChild(bar);
        auditTab.appendChild(docHubWrap);
        auditTab.appendChild(branchAuditSec);
        auditTab.appendChild(hqMonitorSec);

        populateAuditBranchSelect();
      }

      // 4 அனுமதிகளின்படி 3 உள்-டேப்களை மட்டும் காட்டுதல்
      const bDoc = document.getElementById('iaTabBtn_DOC');
      const bBr = document.getElementById('iaTabBtn_BRANCH');
      const bMon = document.getElementById('iaTabBtn_MONITOR');
      if (bDoc) bDoc.style.display = ap.docHub ? '' : 'none';
      if (bBr) bBr.style.display = ap.branchForm ? '' : 'none';
      if (bMon) bMon.style.display = ap.hqMonitor ? '' : 'none';

      if (!window._iaDefaultTabApplied) {
        window._iaDefaultTabApplied = true;
        if (ap.docHub) window.switchInternalAuditSubTab('DOC');
        else if (ap.branchForm) window.switchInternalAuditSubTab('BRANCH');
        else if (ap.hqMonitor) window.switchInternalAuditSubTab('MONITOR');
      }
    }

    window.switchInternalAuditSubTab = function(key) {
      const ap = getAuditPerms();
      const mapAllow = { DOC: ap.docHub, BRANCH: ap.branchForm, MONITOR: ap.hqMonitor };
      if (!mapAllow[key]) return;

      const secMap = { DOC: 'iaSec_DOC_HUB', BRANCH: 'iaSec_BRANCH_AUDIT', MONITOR: 'iaSec_HQ_MONITOR' };
      const btnMap = { DOC: 'iaTabBtn_DOC', BRANCH: 'iaTabBtn_BRANCH', MONITOR: 'iaTabBtn_MONITOR' };

      ['DOC', 'BRANCH', 'MONITOR'].forEach(k => {
        const sEl = document.getElementById(secMap[k]);
        const bEl = document.getElementById(btnMap[k]);
        if (sEl) sEl.classList.toggle('hidden', k !== key);
        if (bEl && mapAllow[k]) {
          bEl.className = (k === key)
            ? 'px-4 py-2 rounded-xl brand-gradient-gold-btn border border-yellow-500 font-black cursor-pointer shadow'
            : 'px-4 py-2 rounded-xl bg-purple-100 text-brand-violet border border-purple-200 font-bold cursor-pointer';
        }
      });

      if (key === 'BRANCH') populateAuditBranchSelect();
      if (key === 'MONITOR') window.loadAdminBranchAuditOverview();
    };

    async function populateAuditBranchSelect() {
      if (!Array.isArray(branchesCache) || branchesCache.length === 0) {
        try {
          const r = await fetch('/api/admin/branches');
          const d = await r.json();
          branchesCache = d.data || [];
        } catch (e) {}
      }
      const sel = document.getElementById('ba_branch_id');
      if (sel && sel.options.length <= 1) {
        sel.innerHTML = `<option value="">-- தணிக்கை செய்யும் கிளை தேர்வு --</option>` +
          (branchesCache || []).map(b => `<option value="${b.id}">${b.branch_name} (${b.branch_code})</option>`).join('');
      }
      const u = getUserObj();
      const byEl = document.getElementById('ba_audit_by');
      if (byEl && u) byEl.value = `${u.full_name || u.username} (${u.username})`;
      const dtEl = document.getElementById('ba_audit_date');
      if (dtEl && !dtEl.value) dtEl.value = new Date().toISOString().slice(0, 10);
    }

    function buildHqAuditMonitorHtml() {
      return `
        <div class="bg-white p-5 rounded-3xl shadow-sm border-2 border-emerald-400 space-y-4">
          <div class="flex flex-wrap justify-between items-center gap-2 border-b border-emerald-100 pb-3">
            <div>
              <h3 class="text-base font-extrabold text-brand-violet">🛡️ கிளை அகத்தணிக்கை கண்காணிப்பு & HQ Approve மையம்</h3>
              <p class="text-[11px] text-slate-500">ஆடிட்டர்களின் HQ அனுமதிக் கோரிக்கைகளை ஒப்புதல் அளித்தல் & கண்டுபிடிக்கப்பட்ட குறைகளைக் கண்காணித்தல்</p>
            </div>
            <button type="button" onclick="window.loadAdminBranchAuditOverview()" class="px-4 py-1.5 bg-emerald-100 hover:bg-emerald-200 text-emerald-950 rounded-xl font-black cursor-pointer">🔄 தணிக்கை நிலை புதுப்பி</button>
          </div>
          <div id="adminPendingAuditReqs" class="space-y-2"></div>
          <div class="overflow-x-auto border-2 border-purple-100 rounded-2xl max-h-96 overflow-y-auto">
            <table class="w-full text-left text-xs">
              <thead class="bg-purple-100 text-brand-violet sticky top-0">
                <tr>
                  <th class="p-2.5">Audit No</th>
                  <th class="p-2.5">கிளை & தணிக்கை காலம்</th>
                  <th class="p-2.5">ஆடிட்டர்</th>
                  <th class="p-2.5">நிலை</th>
                  <th class="p-2.5">பண வித்தியாசம் / குறைகள்</th>
                </tr>
              </thead>
              <tbody id="adminAllAuditsTbody" class="divide-y divide-purple-100"></tbody>
            </table>
          </div>
        </div>
      `;
    }

    function buildBranchAuditFormHtml() {
      const denomRows = DENOMS.map(d => `
        <tr>
          <td class="p-2 font-black text-brand-violet">${d === 1 ? 'Coins (₹1)' : '₹ ' + d}</td>
          <td class="p-1.5"><input type="number" id="ba_sys_c_${d}" readonly class="w-16 border p-1 rounded bg-slate-100 text-right font-mono"></td>
          <td class="p-1.5 text-right font-mono font-bold" id="ba_sys_t_${d}">0</td>
          <td class="p-1.5"><input type="number" id="ba_db_c_${d}" oninput="window.recalcAuditDenoms()" value="0" min="0" class="w-16 border border-amber-300 p-1 rounded bg-white text-right font-mono"></td>
          <td class="p-1.5 text-right font-mono font-bold" id="ba_db_t_${d}">0</td>
          <td class="p-1.5"><input type="number" id="ba_man_c_${d}" oninput="window.recalcAuditDenoms()" value="0" min="0" class="w-16 border border-emerald-400 p-1 rounded bg-white text-right font-mono"></td>
          <td class="p-1.5 text-right font-mono font-bold" id="ba_man_t_${d}">0</td>
        </tr>
      `).join('');

      const toolRows = TOOLS_LIST.map((t, i) => `
        <tr>
          <td class="p-2 font-bold">${t}</td>
          <td class="p-2 text-center"><input type="radio" name="ba_tool_${i}" value="YES" checked> Yes</td>
          <td class="p-2 text-center"><input type="radio" name="ba_tool_${i}" value="NO"> No</td>
          <td class="p-1.5"><input type="text" id="ba_tool_rem_${i}" placeholder="Remarks..." class="w-full border p-1.5 rounded-lg"></td>
        </tr>
      `).join('');

      const regRows = REGISTERS_LIST.map((r, i) => `
        <tr>
          <td class="p-2 font-bold">${r}</td>
          <td class="p-1.5">
            <select id="ba_reg_st_${i}" class="border p-1.5 rounded-lg font-bold bg-white">
              <option value="VERIFIED">✅ Verified</option>
              <option value="PENDING_UPDATE">⚠️ Incomplete / Pending</option>
              <option value="NOT_MAINTAINED">❌ Not Maintained</option>
            </select>
          </td>
          <td class="p-1.5"><input type="text" id="ba_reg_rem_${i}" placeholder="Remarks..." class="w-full border p-1.5 rounded-lg"></td>
        </tr>
      `).join('');

      const fileRows = FILES_LIST.map((f, i) => `
        <tr>
          <td class="p-2 font-bold">${f}</td>
          <td class="p-1.5">
            <select id="ba_file_st_${i}" class="border p-1.5 rounded-lg font-bold bg-white">
              <option value="VERIFIED">✅ Verified</option>
              <option value="MISSING_DOCS">⚠️ Missing Docs</option>
              <option value="NOT_FILED">❌ Not Filed</option>
            </select>
          </td>
          <td class="p-1.5"><input type="text" id="ba_file_rem_${i}" placeholder="Remarks..." class="w-full border p-1.5 rounded-lg"></td>
        </tr>
      `).join('');

      return `
        <div class="bg-white p-5 rounded-3xl border-2 border-brand-gold shadow-sm space-y-4">
          <div class="flex flex-wrap justify-between items-center gap-2 border-b border-purple-100 pb-3">
            <div>
              <h3 class="text-base font-extrabold text-brand-violet">📋 கிளை அகத்தணிக்கைப் படிவம் (Internal Branch Audit Form)</h3>
              <p class="text-[11px] text-slate-500">தலைமையக (HQ) Approve பெற்ற பிறகே கீழே உள்ள தணிக்கைப் படிவம் செயல்பாட்டிற்கு வரும்</p>
            </div>
            <div id="ba_hq_gate_badge" class="px-3 py-1 rounded-xl bg-amber-100 text-amber-950 font-black text-xs">நிலை: கிளை தேர்வு செய்க</div>
          </div>

          <div class="grid grid-cols-1 sm:grid-cols-6 gap-3 bg-purple-50/70 p-3.5 rounded-2xl border border-purple-200">
            <div>
              <label class="block font-bold text-slate-700 mb-1">Date *</label>
              <input type="date" id="ba_audit_date" class="w-full border p-2 rounded-xl bg-white font-bold">
            </div>
            <div>
              <label class="block font-bold text-slate-700 mb-1">Branch *</label>
              <select id="ba_branch_id" onchange="window.onAuditBranchChanged(false)" class="w-full border-2 border-brand-violet p-2 rounded-xl bg-white font-bold text-brand-violet"></select>
            </div>
            <div>
              <label class="block font-bold text-slate-700 mb-1">Audit By (பெயர் & எண்)</label>
              <input type="text" id="ba_audit_by" readonly class="w-full border p-2 rounded-xl bg-slate-100 font-bold">
            </div>
            <div>
              <label class="block font-bold text-slate-700 mb-1">Check-In Time</label>
              <input type="text" id="ba_checkin_time" readonly value="-" class="w-full border p-2 rounded-xl bg-slate-100 font-mono font-bold text-emerald-700">
            </div>
            <div>
              <label class="block font-bold text-slate-700 mb-1">Audited Period From *</label>
              <input type="date" id="ba_period_from" class="w-full border p-2 rounded-xl bg-white font-bold">
            </div>
            <div>
              <label class="block font-bold text-slate-700 mb-1">Audited Period To *</label>
              <input type="date" id="ba_period_to" class="w-full border p-2 rounded-xl bg-white font-bold">
            </div>
          </div>

          <div class="flex flex-wrap items-center justify-between gap-2 bg-amber-50 p-3 rounded-2xl border border-amber-300">
            <div id="ba_prev_audit_hint" class="text-[11px] font-bold text-amber-950">கிளையைத் தேர்வு செய்தால் முந்தைய தணிக்கை விவரம் & அனுமதி நிலை வரும்.</div>
            <div class="flex gap-2">
              <button type="button" id="btnReqHqAuditPerm" onclick="window.requestHqAuditGatePermission()" style="background-color:#723a91;color:#fff;" class="px-4 py-2 rounded-xl font-black shadow cursor-pointer">🔐 தலைமையக Approve கோருக</button>
              <button type="button" onclick="window.checkHqAuditApprovalStatusNow()" class="px-4 py-2 bg-white hover:bg-purple-50 border-2 border-purple-400 text-brand-violet rounded-xl font-black cursor-pointer shadow-xs">🔄 Approve நிலை சரிபார்</button>
            </div>
          </div>
        </div>

        <!-- HQ அனுமதி கிடைத்ததும் திறக்கும் 9 பிரிவுகள் -->
        <div id="ba_locked_form_container" class="hidden space-y-5">
          <div class="bg-white p-4 rounded-3xl border-2 border-purple-200 space-y-3">
            <h4 class="font-black text-brand-violet text-sm">1) Key Movement & Cash Denomination Details (System vs Daybook vs Manual)</h4>
            <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div><label class="block font-bold mb-1">Key Holder as per Movement *</label><input type="text" id="ba_key_mov_holder" placeholder="பதிவேட்டின்படி பெயர்" class="w-full border p-2 rounded-xl"></div>
              <div><label class="block font-bold mb-1">Actual Key Holder *</label><input type="text" id="ba_key_act_holder" placeholder="நேரில் சாவி வைத்திருப்பவர்" class="w-full border p-2 rounded-xl"></div>
              <div><label class="block font-bold mb-1">Key Movement Remarks</label><input type="text" id="ba_key_rem" placeholder="குறிப்பு..." class="w-full border p-2 rounded-xl"></div>
            </div>
            <div class="overflow-x-auto border rounded-2xl">
              <table class="w-full text-left text-xs">
                <thead class="bg-purple-100 text-brand-violet">
                  <tr><th class="p-2">Denomination</th><th class="p-2">System Count</th><th class="p-2 text-right">System Total</th><th class="p-2">Daybook Count</th><th class="p-2 text-right">Daybook Total</th><th class="p-2">Manual Count</th><th class="p-2 text-right">Manual Total</th></tr>
                </thead>
                <tbody class="divide-y">${denomRows}</tbody>
                <tfoot class="bg-amber-50 font-black">
                  <tr><td class="p-2">Total (₹)</td><td></td><td class="p-2 text-right font-mono text-brand-violet" id="ba_tot_sys">₹ 0</td><td></td><td class="p-2 text-right font-mono text-amber-900" id="ba_tot_db">₹ 0</td><td></td><td class="p-2 text-right font-mono text-emerald-800" id="ba_tot_man">₹ 0</td></tr>
                </tfoot>
              </table>
            </div>
            <div id="ba_cash_diff_alert" class="p-2.5 rounded-xl bg-emerald-50 border border-emerald-300 font-bold text-emerald-900">வித்தியாசம்: ₹ 0 (சரியாக உள்ளது)</div>
            <div><label class="block font-bold text-rose-700 mb-1">If different — வித்தியாசத்திற்கான காரணம்:</label><input type="text" id="ba_cash_diff_reason" placeholder="வித்தியாசம் இருந்தால் காரணத்தைக் கட்டாயம் பதியவும்..." class="w-full border-2 border-rose-200 p-2 rounded-xl"></div>
          </div>

          <div class="bg-white p-4 rounded-3xl border-2 border-amber-300 space-y-3">
            <h4 class="font-black text-amber-950 text-sm">2) Hand Gold Packet Verification (கிளை கையில் உள்ள Pledge & GP பாக்கெட்டுகள்)</h4>
            <div class="overflow-x-auto border rounded-2xl max-h-80 overflow-y-auto">
              <table class="w-full text-left text-xs">
                <thead class="bg-amber-100 text-amber-950 sticky top-0">
                  <tr><th class="p-2">Type</th><th class="p-2">கடன் / டேக் எண்</th><th class="p-2">நகை விவரம் & எடை</th><th class="p-2">நகை படம்</th><th class="p-2">As per Physical</th><th class="p-2">If differ Reason</th></tr>
                </thead>
                <tbody id="ba_packets_tbody" class="divide-y"></tbody>
              </table>
            </div>
          </div>

          <div class="bg-white p-4 rounded-3xl border-2 border-emerald-200 space-y-3">
            <h4 class="font-black text-emerald-950 text-sm">3) Tool & Testing Acid Verification</h4>
            <div class="grid grid-cols-1 sm:grid-cols-4 gap-3 bg-emerald-50/60 p-3 rounded-2xl">
              <div><label class="block font-bold mb-1">Weighing Machine Renewal Date</label><input type="date" id="ba_wm_renewal" class="w-full border p-2 rounded-xl bg-white"></div>
              <div><label class="block font-bold mb-1">Weighing Machine Working Test</label><input type="text" id="ba_wm_remarks" placeholder="Working OK" class="w-full border p-2 rounded-xl bg-white"></div>
              <div><label class="block font-bold mb-1">Testing Acid Changed Date</label><input type="date" id="ba_acid_date" class="w-full border p-2 rounded-xl bg-white"></div>
              <div><label class="block font-bold mb-1">Describe Power of Acid</label><input type="text" id="ba_acid_power" placeholder="Good / Weak" class="w-full border p-2 rounded-xl bg-white"></div>
            </div>
            <div class="overflow-x-auto border rounded-2xl">
              <table class="w-full text-left text-xs">
                <thead class="bg-emerald-100 text-emerald-950"><tr><th class="p-2">Tool Type</th><th class="p-2 text-center">Yes</th><th class="p-2 text-center">No</th><th class="p-2">Remarks</th></tr></thead>
                <tbody class="divide-y">${toolRows}</tbody>
              </table>
            </div>
          </div>

          <div class="bg-white p-4 rounded-3xl border-2 border-rose-200 space-y-3">
            <div class="flex justify-between items-center">
              <h4 class="font-black text-rose-900 text-sm">4) தணிக்கை கால கிளை நடவடிக்கைகள் & வவுச்சர் சரிபார்ப்பு</h4>
              <button type="button" onclick="window.loadAuditWorkspaceDetails()" class="px-3 py-1 bg-purple-100 text-brand-violet rounded-xl font-bold cursor-pointer">🔄 நடவடிக்கைகள் & KYC ஏற்று</button>
            </div>
            <div class="overflow-x-auto border rounded-2xl max-h-72 overflow-y-auto">
              <table class="w-full text-left text-xs">
                <thead class="bg-rose-100 text-rose-950 sticky top-0"><tr><th class="p-2">தேதி & வகை</th><th class="p-2">Ref No & விவரம்</th><th class="p-2">வவுச்சர் / படம்</th><th class="p-2">ஆடிட் நிலை</th><th class="p-2">குறை காரணம் & குறிப்பு</th></tr></thead>
                <tbody id="ba_txns_tbody" class="divide-y"></tbody>
              </table>
            </div>
            <h4 class="font-black text-indigo-950 text-sm pt-2">5) புதிய வாடிக்கையாளர் KYC ஆவணங்கள் தணிக்கை</h4>
            <div class="overflow-x-auto border rounded-2xl max-h-64 overflow-y-auto">
              <table class="w-full text-left text-xs">
                <thead class="bg-indigo-100 text-indigo-950 sticky top-0"><tr><th class="p-2">Customer ID & பெயர்</th><th class="p-2">Aadhaar / PAN</th><th class="p-2">ஆவணம்</th><th class="p-2">KYC நிலை</th><th class="p-2">குறை காரணம்</th></tr></thead>
                <tbody id="ba_kycs_tbody" class="divide-y"></tbody>
              </table>
            </div>
          </div>

          <div class="bg-white p-4 rounded-3xl border-2 border-purple-200 space-y-4">
            <div>
              <h4 class="font-black text-brand-violet text-sm mb-2">6) Assets Audit (Asset Tiger vs Manual)</h4>
              <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <input type="text" id="ba_asset_diff" placeholder="Any Difference in Assets?" class="border p-2 rounded-xl">
                <input type="text" id="ba_asset_file_note" placeholder="Verified Asset List submitted to Asset File note..." class="border p-2 rounded-xl">
              </div>
            </div>
            <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div>
                <h4 class="font-black text-brand-violet text-sm mb-2">7) Register Audit (11 பதிவேடுகள்)</h4>
                <div class="overflow-x-auto border rounded-2xl">
                  <table class="w-full text-left text-xs"><thead class="bg-purple-100 text-brand-violet"><tr><th class="p-2">Register Type</th><th class="p-2">Status</th><th class="p-2">Remarks</th></tr></thead><tbody class="divide-y">${regRows}</tbody></table>
                </div>
              </div>
              <div>
                <h4 class="font-black text-brand-violet text-sm mb-2">8) File Audit (9 கோப்புகள்)</h4>
                <div class="overflow-x-auto border rounded-2xl">
                  <table class="w-full text-left text-xs"><thead class="bg-purple-100 text-brand-violet"><tr><th class="p-2">File Type</th><th class="p-2">Status</th><th class="p-2">Remarks</th></tr></thead><tbody class="divide-y">${fileRows}</tbody></table>
                </div>
              </div>
            </div>
          </div>

          <div class="bg-amber-50/90 p-4 rounded-3xl border-2 border-amber-400 space-y-3">
            <h4 class="font-black text-amber-950 text-sm">9) Overall Observations & கிளை ஒப்புதலுக்கு அனுப்புதல்</h4>
            <textarea id="ba_overall_obs" rows="3" placeholder="தணிக்கையாளரின் ஒட்டுமொத்தக் கருத்துக்கள்..." class="w-full border-2 border-amber-300 p-3 rounded-2xl bg-white"></textarea>
            <div class="flex justify-end">
              <button type="button" onclick="window.submitFullBranchAudit()" style="background-color:#059669;color:#fff;" class="px-6 py-3 rounded-2xl font-black text-sm shadow-lg cursor-pointer">
                ✅ தணிக்கையை முடித்து கிளை டெஸ்கிற்கு அனுப்பு (Submit to Branch)
              </button>
            </div>
          </div>
        </div>
      `;
    }

    // வேலை செய்யும் 'Approve நிலை சரிபார்' பொத்தான் ஃபங்ஷன்
    window.checkHqAuditApprovalStatusNow = async function() {
      const brId = parseInt(document.getElementById('ba_branch_id')?.value) || 0;
      if (!brId) {
        return alert("⚠️ முதலில் Branch பட்டியலில் தணிக்கை செய்யும் கிளையைத் தேர்வு செய்யவும்!");
      }
      await window.onAuditBranchChanged(true);
    };

    window.onAuditBranchChanged = async function(showFeedbackAlert = false) {
      const brId = parseInt(document.getElementById('ba_branch_id')?.value) || 0;
      const u = getUserObj();
      if (!brId) return;

      try {
        const res = await fetch(`/api/audit/branch/${brId}/init-info?auditor_id=${u?.id || 0}&t=` + Date.now());
        const out = await res.json();
        if (!res.ok) {
          if (showFeedbackAlert) alert("❌ பிழை: " + (out.detail || "தகவல் பெற முடியவில்லை"));
          return;
        }

        const fromEl = document.getElementById('ba_period_from');
        const toEl = document.getElementById('ba_period_to');
        if (out.suggested_from_date && fromEl) fromEl.value = out.suggested_from_date;
        if (toEl && !toEl.value) toEl.value = new Date().toISOString().slice(0, 10);

        sysDenomCache = out.system_denomination || {};
        DENOMS.forEach(d => {
          const el = document.getElementById(`ba_sys_c_${d}`);
          if (el) el.value = parseInt(sysDenomCache[d] || sysDenomCache[String(d)] || 0);
        });
        window.recalcAuditDenoms();

        const hint = document.getElementById('ba_prev_audit_hint');
        const badge = document.getElementById('ba_hq_gate_badge');
        const formBox = document.getElementById('ba_locked_form_container');
        const reqBtn = document.getElementById('btnReqHqAuditPerm');

        activeAuditSession = out.active_session || null;

        if (activeAuditSession && activeAuditSession.hq_permission_status === 'APPROVED_IN_PROGRESS') {
          badge.innerHTML = `✅ HQ அனுமதி கிடைத்தது (${activeAuditSession.audit_no})`;
          badge.className = 'px-3 py-1 rounded-xl bg-emerald-100 text-emerald-900 font-black text-xs';
          document.getElementById('ba_checkin_time').value = (activeAuditSession.check_in_time || '').replace('T', ' ').slice(0, 19);
          if (activeAuditSession.period_from) fromEl.value = activeAuditSession.period_from;
          if (activeAuditSession.period_to) toEl.value = activeAuditSession.period_to;
          formBox.classList.remove('hidden');
          if (reqBtn) reqBtn.classList.add('hidden');
          hint.innerText = `✅ HQ அனுமதி வழங்கப்பட்டுள்ளது! Check-In நேரம்: ${document.getElementById('ba_checkin_time').value}. கீழே உள்ள தணிக்கைப் படிவத்தைப் பூர்த்தி செய்யலாம்.`;
          if (showFeedbackAlert) alert(`✅ அனுமதி கிடைத்துவிட்டது (${activeAuditSession.audit_no})! கீழே உள்ள தணிக்கைப் படிவம் திறக்கப்பட்டுள்ளது.`);
          await window.loadAuditWorkspaceDetails();
        } else if (activeAuditSession && activeAuditSession.hq_permission_status === 'PENDING_HQ_APPROVAL') {
          badge.innerHTML = `⏳ HQ அனுமதி நிலுவையில் (${activeAuditSession.audit_no})`;
          badge.className = 'px-3 py-1 rounded-xl bg-amber-200 text-amber-950 font-black text-xs';
          formBox.classList.add('hidden');
          if (reqBtn) reqBtn.classList.add('hidden');
          hint.innerText = `⏳ கோரிக்கை (${activeAuditSession.audit_no}) இன்னும் HQ ஒப்புதலுக்காக நிலுவையில் உள்ளது. டேப் 3 (HQ Approve மையம்)-ல் Approve செய்த பின் மீண்டும் சரிபார்க்கவும்.`;
          if (showFeedbackAlert) alert(`⏳ கோரிக்கை (${activeAuditSession.audit_no}) இன்னும் தலைமையக ஒப்புதலுக்காக நிலுவையில் உள்ளது!`);
        } else {
          badge.innerHTML = `🔒 HQ Approve தேவை`;
          badge.className = 'px-3 py-1 rounded-xl bg-rose-100 text-rose-900 font-black text-xs';
          formBox.classList.add('hidden');
          if (reqBtn) reqBtn.classList.remove('hidden');
          hint.innerText = out.last_audit
            ? `முந்தைய தணிக்கை (${out.last_audit.audit_no}) ${out.last_audit.period_to} வரை முடிந்துள்ளது. அடுத்த தேதி (${out.suggested_from_date}) தானாகத் தேர்வு செய்யப்பட்டுள்ளது.`
            : `இந்தக் கிளைக்கான முதல் தணிக்கை. தேதிகளைச் சரிபார்த்து தலைமையக Approve கோரவும்.`;
          if (showFeedbackAlert) alert(`ℹ️ இந்தக் கிளைக்கு இன்னும் தணிக்கை அனுமதிக் கோரிக்கை அனுப்பப்படவில்லை. முதலில் "தலைமையக Approve கோருக" அழுத்தவும்.`);
        }
      } catch (e) {
        if (showFeedbackAlert) alert("❌ இணைப்புப் பிழை: " + e.message);
      }
    };

    window.requestHqAuditGatePermission = async function() {
      const brId = parseInt(document.getElementById('ba_branch_id')?.value) || 0;
      const u = getUserObj();
      if (!brId || !u) return alert("கிளையைத் தேர்வு செய்யவும்.");

      const res = await fetch('/api/audit/branch/request-permission', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          branch_id: brId,
          auditor_id: u.id,
          audit_date: document.getElementById('ba_audit_date')?.value,
          period_from: document.getElementById('ba_period_from')?.value,
          period_to: document.getElementById('ba_period_to')?.value
        })
      });
      const out = await res.json();
      alert(res.ok ? out.message : ("❌ " + (out.detail || "பிழை")));
      if (res.ok) await window.onAuditBranchChanged(false);
    };

    window.recalcAuditDenoms = function() {
      let tSys = 0, tDb = 0, tMan = 0;
      DENOMS.forEach(d => {
        const sc = parseInt(document.getElementById(`ba_sys_c_${d}`)?.value) || 0;
        const dc = parseInt(document.getElementById(`ba_db_c_${d}`)?.value) || 0;
        const mc = parseInt(document.getElementById(`ba_man_c_${d}`)?.value) || 0;
        const sv = sc * d, dv = dc * d, mv = mc * d;
        tSys += sv; tDb += dv; tMan += mv;
        const stEl = document.getElementById(`ba_sys_t_${d}`); if (stEl) stEl.innerText = sv.toLocaleString('en-IN');
        const dtEl = document.getElementById(`ba_db_t_${d}`); if (dtEl) dtEl.innerText = dv.toLocaleString('en-IN');
        const mtEl = document.getElementById(`ba_man_t_${d}`); if (mtEl) mtEl.innerText = mv.toLocaleString('en-IN');
      });
      document.getElementById('ba_tot_sys').innerText = `₹ ${tSys.toLocaleString('en-IN')}`;
      document.getElementById('ba_tot_db').innerText = `₹ ${tDb.toLocaleString('en-IN')}`;
      document.getElementById('ba_tot_man').innerText = `₹ ${tMan.toLocaleString('en-IN')}`;

      const diffBox = document.getElementById('ba_cash_diff_alert');
      if (tSys === tDb && tDb === tMan) {
        diffBox.innerText = `✅ வித்தியாசம் இல்லை (System ₹${tSys} = Daybook ₹${tDb} = Manual ₹${tMan})`;
        diffBox.className = 'p-2.5 rounded-xl bg-emerald-50 border border-emerald-300 font-bold text-emerald-900';
      } else {
        diffBox.innerText = `⚠️ வித்தியாசம் உள்ளது! Sys vs Manual: ₹${tMan - tSys} | Daybook vs Manual: ₹${tMan - tDb} — கீழே காரணத்தைக் கட்டாயம் பதியவும்!`;
        diffBox.className = 'p-2.5 rounded-xl bg-rose-100 border-2 border-rose-400 font-black text-rose-900';
      }
    };

    window.loadAuditWorkspaceDetails = async function() {
      const brId = parseInt(document.getElementById('ba_branch_id')?.value) || 0;
      const pFrom = document.getElementById('ba_period_from')?.value;
      const pTo = document.getElementById('ba_period_to')?.value;
      if (!brId || !pFrom || !pTo) return;

      const res = await fetch(`/api/audit/branch/${brId}/workspace-data?period_from=${pFrom}&period_to=${pTo}&t=` + Date.now());
      const out = await res.json();
      workspaceCache = out || {};

      const allPkts = [
        ...(out.gl_packets || []).map(g => ({
          type: 'PLEDGE (GL)', ref_no: g.loan_no,
          info: `Net: ${g.net_weight}g | Loan: ₹${g.loan_amount}`,
          photo: g.ornament_photo_url
        })),
        ...(out.gp_packets || []).map(p => ({
          type: 'GP', ref_no: p.item_tag_no,
          info: `${p.item_type} | Net: ${p.net_weight}g (${p.purity})`,
          photo: p.item_photo_url
        }))
      ];
      workspaceCache._combinedPackets = allPkts;

      const pktTbody = document.getElementById('ba_packets_tbody');
      if (pktTbody) {
        pktTbody.innerHTML = allPkts.length === 0
          ? `<tr><td colspan="6" class="p-3 text-center text-slate-400">கிளை கையில் பாக்கெட்டுகள் இல்லை</td></tr>`
          : allPkts.map((pk, idx) => `
              <tr>
                <td class="p-2 font-bold">${pk.type}</td>
                <td class="p-2 font-mono font-black text-brand-violet">${pk.ref_no}</td>
                <td class="p-2">${pk.info}</td>
                <td class="p-2">${pk.photo ? `<a href="${pk.photo}" target="_blank" class="text-indigo-700 underline font-bold">🖼️ படம்</a>` : '-'}</td>
                <td class="p-2"><select id="ba_pkt_st_${idx}" class="border p-1 rounded font-bold bg-white"><option value="VERIFIED">✅ Verified</option><option value="QUERY">🚨 Query / Differ</option></select></td>
                <td class="p-2"><input type="text" id="ba_pkt_rsn_${idx}" placeholder="If differ reason..." class="w-full border p-1 rounded"></td>
              </tr>
            `).join('');
      }

      const txns = out.period_transactions || [];
      const txnTbody = document.getElementById('ba_txns_tbody');
      if (txnTbody) {
        txnTbody.innerHTML = txns.length === 0
          ? `<tr><td colspan="5" class="p-3 text-center text-slate-400">இந்த நாட்களில் நடவடிக்கைகள் இல்லை</td></tr>`
          : txns.map((t, idx) => `
              <tr>
                <td class="p-2 font-mono">${t.date}<br><b>${t.type}</b></td>
                <td class="p-2"><b class="text-brand-violet">${t.ref_no}</b> (₹${t.amount || 0})<br><span class="text-[11px]">${t.details}</span></td>
                <td class="p-2">${t.doc_url ? `<a href="${t.doc_url}" target="_blank" class="px-2 py-0.5 bg-indigo-100 text-indigo-900 rounded font-bold">📄 வவுச்சர்</a>` : 'No File'}</td>
                <td class="p-2"><select id="ba_txn_st_${idx}" class="border p-1 rounded font-bold bg-white"><option value="OK">✅ OK</option><option value="REPORT">🚩 Report</option></select></td>
                <td class="p-2 flex gap-1">
                  <select id="ba_txn_rsn_type_${idx}" class="border p-1 rounded text-[11px] bg-white">
                    <option value="Sign Missing">Sign Missing</option><option value="Voucher Missing">Voucher Missing</option><option value="Document Missing">Document Missing</option><option value="Fake Sign">Fake Sign</option><option value="Other">Other</option>
                  </select>
                  <input type="text" id="ba_txn_rem_${idx}" placeholder="குறிப்பு..." class="border p-1 rounded w-full">
                </td>
              </tr>
            `).join('');
      }

      const kycs = out.period_kycs || [];
      const kycTbody = document.getElementById('ba_kycs_tbody');
      if (kycTbody) {
        kycTbody.innerHTML = kycs.length === 0
          ? `<tr><td colspan="5" class="p-3 text-center text-slate-400">இந்த நாட்களில் புதிய KYC இல்லை</td></tr>`
          : kycs.map((k, idx) => `
              <tr>
                <td class="p-2 font-mono"><b>${k.customer_code || k.id}</b> — ${k.full_name}</td>
                <td class="p-2 font-mono">${k.aadhaar_no || '-'} / ${k.pan_no || '-'}</td>
                <td class="p-2">${k.kyc_doc_url || k.photo_url ? `<a href="${k.kyc_doc_url || k.photo_url}" target="_blank" class="text-indigo-700 underline font-bold">🪪 KYC பார்</a>` : '-'}</td>
                <td class="p-2"><select id="ba_kyc_st_${idx}" class="border p-1 rounded font-bold bg-white"><option value="OK">✅ OK</option><option value="REPORT">🚩 Report</option></select></td>
                <td class="p-2"><input type="text" id="ba_kyc_rem_${idx}" placeholder="KYC குறை காரணம்..." class="border p-1 rounded w-full"></td>
              </tr>
            `).join('');
      }
    };

    window.submitFullBranchAudit = async function() {
      if (!activeAuditSession) return alert("HQ அனுமதி பெற்ற தணிக்கை அமர்வு இல்லை.");
      const sysJson = {}, dbJson = {}, manJson = {};
      let tSys = 0, tDb = 0, tMan = 0;
      DENOMS.forEach(d => {
        const sc = parseInt(document.getElementById(`ba_sys_c_${d}`)?.value) || 0;
        const dc = parseInt(document.getElementById(`ba_db_c_${d}`)?.value) || 0;
        const mc = parseInt(document.getElementById(`ba_man_c_${d}`)?.value) || 0;
        sysJson[d] = sc; dbJson[d] = dc; manJson[d] = mc;
        tSys += sc * d; tDb += dc * d; tMan += mc * d;
      });

      const pktResults = (workspaceCache._combinedPackets || []).map((pk, i) => ({
        packet_type: pk.type, ref_no: pk.ref_no, info: pk.info,
        status: document.getElementById(`ba_pkt_st_${i}`)?.value || 'VERIFIED',
        reason: document.getElementById(`ba_pkt_rsn_${i}`)?.value.trim() || ''
      }));

      const txnReports = (workspaceCache.period_transactions || []).map((t, i) => ({
        date: t.date, type: t.type, ref_no: t.ref_no,
        status: document.getElementById(`ba_txn_st_${i}`)?.value || 'OK',
        reason_type: document.getElementById(`ba_txn_rsn_type_${i}`)?.value || '',
        remarks: document.getElementById(`ba_txn_rem_${i}`)?.value.trim() || ''
      })).filter(x => x.status === 'REPORT');

      const kycReports = (workspaceCache.period_kycs || []).map((k, i) => ({
        customer_code: k.customer_code || String(k.id), full_name: k.full_name,
        status: document.getElementById(`ba_kyc_st_${i}`)?.value || 'OK',
        remarks: document.getElementById(`ba_kyc_rem_${i}`)?.value.trim() || ''
      })).filter(x => x.status === 'REPORT');

      const toolsObj = {
        weighing_machine_renewal: document.getElementById('ba_wm_renewal')?.value || '',
        weighing_machine_remarks: document.getElementById('ba_wm_remarks')?.value || '',
        acid_changed_date: document.getElementById('ba_acid_date')?.value || '',
        acid_power_remarks: document.getElementById('ba_acid_power')?.value || '',
        items: TOOLS_LIST.map((t, i) => ({
          tool: t,
          available: document.querySelector(`input[name="ba_tool_${i}"]:checked`)?.value || 'YES',
          remarks: document.getElementById(`ba_tool_rem_${i}`)?.value.trim() || ''
        }))
      };

      const regsObj = REGISTERS_LIST.map((r, i) => ({
        register: r, status: document.getElementById(`ba_reg_st_${i}`)?.value || 'VERIFIED', remarks: document.getElementById(`ba_reg_rem_${i}`)?.value.trim() || ''
      }));

      const filesObj = FILES_LIST.map((f, i) => ({
        file: f, status: document.getElementById(`ba_file_st_${i}`)?.value || 'VERIFIED', remarks: document.getElementById(`ba_file_rem_${i}`)?.value.trim() || ''
      }));

      const res = await fetch(`/api/audit/branch/${activeAuditSession.id}/submit`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          period_from: document.getElementById('ba_period_from')?.value,
          period_to: document.getElementById('ba_period_to')?.value,
          key_holder_movement: document.getElementById('ba_key_mov_holder')?.value.trim(),
          key_holder_actual: document.getElementById('ba_key_act_holder')?.value.trim(),
          key_movement_remarks: document.getElementById('ba_key_rem')?.value.trim(),
          denom_system_json: sysJson, denom_daybook_json: dbJson, denom_manual_json: manJson,
          total_system_cash: tSys, total_daybook_cash: tDb, total_manual_cash: tMan,
          cash_diff_reason: document.getElementById('ba_cash_diff_reason')?.value.trim(),
          packet_audit_json: pktResults, tools_audit_json: toolsObj,
          txn_reports_json: txnReports, kyc_reports_json: kycReports,
          assets_audit_json: { difference: document.getElementById('ba_asset_diff')?.value.trim(), file_note: document.getElementById('ba_asset_file_note')?.value.trim() },
          registers_audit_json: regsObj, files_audit_json: filesObj,
          overall_observations: document.getElementById('ba_overall_obs')?.value.trim(),
          branch_staff_list_json: workspaceCache.branch_staffs || []
        })
      });
      const out = await res.json();
      alert(res.ok ? out.message : ("❌ " + (out.detail || "பிழை")));
      if (res.ok) await window.onAuditBranchChanged(false);
    };

    // ==================== HQ Approve & கண்காணிப்பு மையம் (Internal Audit டேப் 3) ====================
    window.loadAdminBranchAuditOverview = async function() {
      try {
        const res = await fetch('/api/audit/admin/overview?t=' + Date.now());
        const out = await res.json();
        const reqBox = document.getElementById('adminPendingAuditReqs');
        if (reqBox) {
          const pends = out.pending_hq_approvals || [];
          reqBox.innerHTML = pends.length === 0
            ? `<div class="text-[11px] text-slate-500 font-bold">நிலுவையில் உள்ள HQ தணிக்கை அனுமதிக் கோரிக்கைகள் இல்லை.</div>`
            : pends.map(p => `
                <div class="p-3 rounded-2xl bg-amber-50 border-2 border-amber-400 flex flex-wrap justify-between items-center gap-2">
                  <div><b>🔐 ${p.audit_no}</b> — <b>${p.branch_name}</b> | Auditor: <b>${p.auditor_name}</b> | Period: ${p.period_from} to ${p.period_to}</div>
                  <div class="flex gap-2">
                    <button type="button" onclick="window.decideHqAuditPerm(${p.id}, 'APPROVE')" style="background-color:#059669;color:#fff;" class="px-4 py-1.5 rounded-xl font-black cursor-pointer">✅ Approve அளி</button>
                    <button type="button" onclick="window.decideHqAuditPerm(${p.id}, 'REJECT')" style="background-color:#e11d48;color:#fff;" class="px-3.5 py-1.5 rounded-xl font-bold cursor-pointer">✕ நிராகரி</button>
                  </div>
                </div>
              `).join('');
        }

        const tbody = document.getElementById('adminAllAuditsTbody');
        if (tbody) {
          const all = out.all_audits || [];
          const flags = out.open_flags || [];
          tbody.innerHTML = all.length === 0
            ? `<tr><td colspan="5" class="p-3 text-center text-slate-400">தணிக்கை பதிவுகள் இல்லை</td></tr>`
            : all.map(a => {
                const aFlags = flags.filter(f => f.audit_id === a.id);
                return `
                  <tr>
                    <td class="p-2.5 font-mono font-black text-brand-violet">${a.audit_no}</td>
                    <td class="p-2.5"><b>${a.branch_name}</b><br><span class="text-[10px]">${a.period_from} to ${a.period_to}</span></td>
                    <td class="p-2.5">${a.auditor_name}</td>
                    <td class="p-2.5"><span class="px-2 py-0.5 rounded font-bold text-[10px] bg-purple-100 text-brand-violet">${a.hq_permission_status}</span></td>
                    <td class="p-2.5 text-[11px] ${aFlags.length > 0 ? 'text-rose-700 font-bold' : 'text-emerald-700'}">
                      ${aFlags.length > 0 ? aFlags.map(f => `🚩 [${f.flag_category}] ${f.ref_code}: ${f.remarks}`).join('<br>') : '✅ குறைகள் இல்லை'}
                    </td>
                  </tr>
                `;
              }).join('');
        }
      } catch (e) {}
    };

    window.decideHqAuditPerm = async function(auditId, decision) {
      const u = getUserObj();
      const res = await fetch(`/api/audit/branch/${auditId}/hq-decision`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ decision: decision, approver_id: u?.id || 1 })
      });
      const out = await res.json();
      alert(res.ok ? out.message : ("❌ " + out.detail));
      if (res.ok) await window.loadAdminBranchAuditOverview();
    };

    // ==================== கிளை டெஸ்கில் துடிக்கும் சாரளம் & A4 Print ====================
    async function pollBranchPendingAuditSignoff() {
      const u = getUserObj();
      if (!u?.branch_id) return;
      try {
        const res = await fetch(`/api/audit/branch/${u.branch_id}/pending-signoff?t=` + Date.now());
        const out = await res.json();
        const cnt = out.pending_count || 0;

        let btn = document.getElementById('btnFloatingBranchAuditBlink');
        if (!btn && (cnt > 0 || (out.audits || []).length > 0)) {
          btn = document.createElement('button');
          btn.type = 'button';
          btn.id = 'btnFloatingBranchAuditBlink';
          btn.style.cssText = 'position:fixed; bottom:168px; right:18px; z-index:9999; background:linear-gradient(135deg,#b45309,#78350f); color:#fef08a; border:2px solid #f7dc7c; padding:10px 16px; border-radius:999px; font-size:12px; font-weight:900; cursor:pointer; box-shadow:0 6px 20px rgba(0,0,0,0.35);';
          btn.onclick = () => window.openBranchAuditSignoffModal();
          document.body.appendChild(btn);
        }
        if (btn) {
          btn.innerHTML = cnt > 0 ? `📋 கிளை தணிக்கை அறிக்கை (${cnt} புதியது!)` : `📋 கிளை தணிக்கை அறிக்கைகள்`;
          if (cnt > 0) btn.classList.add('audit-blinking-alert');
          else btn.classList.remove('audit-blinking-alert');
        }
      } catch (e) {}
    }

    window.openBranchAuditSignoffModal = async function() {
      const u = getUserObj();
      if (!u?.branch_id) return;
      const m = document.getElementById('branchAuditSignoffModal');
      m.classList.remove('hidden'); m.style.display = 'flex';

      const res = await fetch(`/api/audit/branch/${u.branch_id}/pending-signoff?t=` + Date.now());
      const out = await res.json();
      const audits = out.audits || [];
      const area = document.getElementById('printableAuditSheetArea');

      if (audits.length === 0) {
        area.innerHTML = `<p class="text-center text-slate-400 py-6">தணிக்கை அறிக்கைகள் இல்லை.</p>`;
        return;
      }

      const a = audits[0];
      const staffs = a.branch_staff_list_json || [];
      const isSigned = a.hq_permission_status === 'BRANCH_SIGNED_OFF';

      area.innerHTML = `
        <div class="border-2 border-slate-800 p-4 rounded-2xl space-y-3 bg-white">
          <div class="text-center border-b-2 border-slate-800 pb-2">
            <h2 class="text-base font-black text-brand-violet">MUTHUSISE GOLD PRODUCT PRIVATE LIMITED — INTERNAL BRANCH AUDIT REPORT</h2>
            <p class="text-[11px] font-bold">Audit No: ${a.audit_no} | Date: ${a.audit_date} | Period: ${a.period_from} to ${a.period_to}</p>
            <p class="text-[11px]">Auditor: <b>${a.auditor_name} (${a.auditor_emp_code})</b> | Check-In: ${(a.check_in_time || '').replace('T', ' ').slice(0, 19)}</p>
          </div>
          <div class="grid grid-cols-3 gap-2 bg-slate-50 p-2.5 rounded-xl border">
            <div>System Cash: <b>₹${a.total_system_cash}</b></div>
            <div>Daybook Cash: <b>₹${a.total_daybook_cash}</b></div>
            <div>Physical Cash: <b>₹${a.total_manual_cash}</b></div>
            <div class="col-span-3 text-rose-700 font-bold">Cash Difference Reason: ${a.cash_diff_reason || 'None'}</div>
          </div>
          <div class="p-2.5 rounded-xl border bg-amber-50/50">
            <b>Overall Observations by Auditor:</b>
            <p class="mt-1">${a.overall_observations || '-'}</p>
          </div>
          <div>
            <b>தணிக்கை காலத்தில் கிளையில் பணியாற்றிய பணியாளர்கள் & கருத்துக்கள்:</b>
            <div class="space-y-2 mt-2">
              ${staffs.map((s, idx) => `
                <div class="flex flex-wrap justify-between items-center gap-2 border p-2 rounded-xl">
                  <span><b>${s.full_name}</b> (${s.username}) — ${s.is_manager ? 'Branch Incharge' : 'Staff'}</span>
                  ${isSigned
                    ? `<span class="text-emerald-800 font-bold">${(a.branch_staff_remarks_json?.[idx]?.remark) || 'Agreed'} | Sign: ____________</span>`
                    : `<input type="text" id="ba_st_rem_${idx}" placeholder="பணியாளர் கருத்து..." class="border p-1.5 rounded-lg w-64">`}
                </div>
              `).join('')}
            </div>
          </div>
          ${!isSigned ? `
            <div class="bg-purple-50 p-3 rounded-2xl border border-purple-300 space-y-2">
              <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <select id="ba_br_acc_status" class="border p-2 rounded-xl font-bold bg-white">
                  <option value="ACCEPTED">✅ Accepted (தணிக்கை அறிக்கையை ஏற்கிறோம்)</option>
                  <option value="DISPUTED">⚠️ Accepted with Remarks (கருத்துக்களுடன் ஏற்கிறோம்)</option>
                </select>
                <input type="text" id="ba_br_mgr_rem" placeholder="Branch Manager / Incharge Remarks *" class="border p-2 rounded-xl bg-white">
              </div>
              <button type="button" onclick="window.submitBranchAuditSignoff(${a.id}, ${staffs.length})" style="background-color:#059669;color:#fff;" class="w-full py-2.5 rounded-xl font-black cursor-pointer">
                ✍️ கிளை ஒப்புதல் & கருத்துக்களைச் சமர்ப்பி (Submit Sign-Off)
              </button>
            </div>
          ` : `
            <div class="pt-4 grid grid-cols-3 gap-4 text-center font-bold border-t">
              <div>______________________<br>Internal Auditor Sign</div>
              <div>______________________<br>Staff Signature</div>
              <div>______________________<br>Branch Manager / Incharge Sign</div>
            </div>
          `}
        </div>
      `;
    };

    window.closeBranchAuditSignoffModal = function() {
      const m = document.getElementById('branchAuditSignoffModal');
      if (m) { m.classList.add('hidden'); m.style.display = 'none'; }
    };

    window.submitBranchAuditSignoff = async function(auditId, staffCount) {
      const stRems = [];
      for (let i = 0; i < staffCount; i++) {
        stRems.push({ remark: document.getElementById(`ba_st_rem_${i}`)?.value.trim() || 'Agreed' });
      }
      const res = await fetch(`/api/audit/branch/${auditId}/signoff`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          branch_acceptance_status: document.getElementById('ba_br_acc_status')?.value || 'ACCEPTED',
          branch_incharge_remarks: document.getElementById('ba_br_mgr_rem')?.value.trim() || '',
          branch_staff_remarks_json: stRems
        })
      });
      const out = await res.json();
      alert(res.ok ? out.message : ("❌ " + out.detail));
      if (res.ok) {
        await window.openBranchAuditSignoffModal();
        await pollBranchPendingAuditSignoff();
      }
    };

    setInterval(syncInternalAuditTabsAndPerms, 900);
    setInterval(pollBranchPendingAuditSignoff, 15000);
    setTimeout(syncInternalAuditTabsAndPerms, 300);
  })();

// ===== Extracted from index.html (Lines 19107 - 19663) =====
  (function initEnterpriseAmsV2System() {
    if (window._enterpriseAmsV2Ready) return;
    window._enterpriseAmsV2Ready = true;

    let amsAssetsCache = [];
    let amsPhotoBase64 = '';
    let amsBillBase64 = '';

    function getUserObj() {
      return window.currentUser || JSON.parse(localStorage.getItem('gold_app_user') || 'null');
    }

    function getAmsPerms() {
      const u = getUserObj();
      const p = u?.permissions || {};
      const hqApprove = Boolean(p.can_ams_hq_approve === true);
      const branchReq = Boolean(p.can_ams_branch_view_req === true);
      const createAsset = Boolean(p.can_ams_create_asset === true);
      const canPrint = Boolean(p.can_ams_print === true);
      const showTopTab = Boolean(hqApprove || branchReq || createAsset || canPrint);
      return { u, hqApprove, branchReq, createAsset, canPrint, showTopTab };
    }

    // படத்தைச் சுருக்கி Base64-ஆக மாற்றும் உதவி ஃபங்ஷன் (வேகமான சேமிப்பிற்கு)
    function compressFileToDataUrl(file, callback) {
      if (!file) return callback('');
      const reader = new FileReader();
      reader.onload = function(e) {
        if (!file.type.startsWith('image/')) {
          return callback(e.target.result);
        }
        const img = new Image();
        img.onload = function() {
          const canvas = document.createElement('canvas');
          const maxW = 900;
          const scale = img.width > maxW ? (maxW / img.width) : 1;
          canvas.width = img.width * scale;
          canvas.height = img.height * scale;
          const ctx = canvas.getContext('2d');
          ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
          callback(canvas.toDataURL('image/jpeg', 0.78));
        };
        img.src = e.target.result;
      };
      reader.readAsDataURL(file);
    }

    function ensureAmsTopTabAndPage() {
      const mainDash = document.getElementById('mainDashboard');
      const navBox = document.getElementById('navButtonsContainer');
      if (!mainDash || !navBox) return;

      const ap = getAmsPerms();

      // 1. மேல் மெனு பட்டையில் '🏢 AMS' தனி டேப் பொத்தான்
      let navBtn = document.getElementById('btn_amsHubTab');
      if (!ap.showTopTab) {
        if (navBtn) navBtn.remove();
        const pg = document.getElementById('amsHubTab');
        if (pg) pg.classList.add('hidden');
        return;
      }

      if (!navBtn) {
        navBtn = document.createElement('button');
        navBtn.type = 'button';
        navBtn.id = 'btn_amsHubTab';
        navBtn.innerHTML = '🏢 AMS';
        navBtn.className = 'px-3.5 py-1.5 text-xs font-bold rounded-xl bg-purple-900 bg-opacity-40 text-purple-100 hover:bg-opacity-60 border border-purple-400 cursor-pointer';
        navBtn.onclick = () => window.switchTab('amsHubTab');
        navBox.appendChild(navBtn);
      }

      // 2. பிரதான திரை (#amsHubTab)
      if (!document.getElementById('amsHubTab')) {
        const sec = document.createElement('div');
        sec.id = 'amsHubTab';
        sec.className = 'hidden space-y-5';
        sec.innerHTML = `
          <div class="bg-white p-5 rounded-3xl shadow-sm border-2 border-indigo-400 space-y-4 text-xs">
            <div class="flex flex-wrap justify-between items-center gap-2 border-b border-indigo-100 pb-3">
              <div>
                <h2 class="text-base font-extrabold text-brand-violet">🏢 AMS — Asset Management System (நிறுவன சொத்துக்கள் மேலாண்மை)</h2>
                <p class="text-[11px] text-slate-500">சொத்துப் பதிவு (படம் & பில் உடன்) ➔ QR Sticker & A4 Register Print ➔ Repair / Non-Working / Damaged / Transfer / Scrap ஒப்புதல்</p>
              </div>
              <div class="flex flex-wrap gap-2">
                <select id="ams_filter_branch" onchange="window.loadAmsDashboardData()" class="border border-purple-300 p-1.5 rounded-xl font-bold bg-purple-50 text-brand-violet"></select>
                <button type="button" id="btnAmsPrintQr" onclick="window.openAmsQrStickerPrint()" class="px-3.5 py-1.5 bg-amber-100 hover:bg-amber-200 text-amber-950 border border-amber-400 rounded-xl font-black cursor-pointer">🏷️ QR Stickers பிரிண்ட்</button>
                <button type="button" id="btnAmsPrintA4" onclick="window.openAmsA4RegisterPrint()" class="px-3.5 py-1.5 bg-indigo-100 hover:bg-indigo-200 text-indigo-950 border border-indigo-400 rounded-xl font-black cursor-pointer">🖨️ A4 பதிவேடு பிரிண்ட்</button>
                <button type="button" onclick="window.loadAmsDashboardData()" class="px-3.5 py-1.5 bg-purple-100 text-brand-violet rounded-xl font-black cursor-pointer">🔄 புதுப்பி</button>
              </div>
            </div>

            <!-- 5 KPI அட்டைகள் -->
            <div class="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
              <div class="p-3 rounded-2xl bg-purple-50 border border-purple-300">
                <span class="text-purple-900 block font-bold text-[10.5px]">மொத்த சொத்துக்கள்:</span>
                <b id="ams_kpi_total" class="text-lg font-black text-brand-violet">0</b>
              </div>
              <div class="p-3 rounded-2xl bg-emerald-50 border border-emerald-300">
                <span class="text-emerald-900 block font-bold text-[10.5px]">நல்ல நிலையில் (Working):</span>
                <b id="ams_kpi_work" class="text-lg font-black text-emerald-700">0</b>
              </div>
              <div class="p-3 rounded-2xl bg-rose-50 border border-rose-300">
                <span class="text-rose-900 block font-bold text-[10.5px]">Repair / Damaged / Off:</span>
                <b id="ams_kpi_issue" class="text-lg font-black text-rose-700">0</b>
              </div>
              <div class="p-3 rounded-2xl bg-orange-50 border border-orange-300">
                <span class="text-orange-900 block font-bold text-[10.5px]">30-நாள் Renewal எச்சரிக்கை:</span>
                <b id="ams_kpi_ren" class="text-lg font-black text-orange-700">0</b>
              </div>
              <div class="p-3 rounded-2xl bg-amber-50 border border-amber-300">
                <span class="text-amber-900 block font-bold text-[10.5px]">மொத்த சொத்து மதிப்பு:</span>
                <b id="ams_kpi_val" class="text-lg font-black text-amber-950">₹ 0</b>
              </div>
            </div>

            <!-- புதிய சொத்து பதிவுப் படிவம் (அனுமதி 14C உள்ளவர்களுக்கு மட்டும் தெரியும்) -->
            <div id="amsCreateAssetSection" class="bg-purple-50/70 p-4 rounded-2xl border-2 border-purple-300 space-y-3">
              <div class="font-black text-brand-violet text-sm">➕ புதிய சொத்து பதிவு (Asset Tag ID தானாக உருவாகும்)</div>
              <div class="grid grid-cols-1 sm:grid-cols-4 gap-2.5">
                <div>
                  <label class="block font-bold mb-1">கிளை (Branch) *</label>
                  <select id="ams_new_branch" class="w-full border p-2 rounded-xl bg-white font-bold text-brand-violet"></select>
                </div>
                <div>
                  <label class="block font-bold mb-1">பிரிவு (Category) *</label>
                  <select id="ams_new_cat" class="w-full border p-2 rounded-xl bg-white font-bold">
                    <option value="SEC">SEC - பாதுகாப்பு & லாக்கர் / CCTV</option>
                    <option value="APP">APP - எடை இயந்திரம் & நகை சோதனை</option>
                    <option value="ITE">ITE - கணினி / பிரிண்டர் / UPS</option>
                    <option value="FUR">FUR - நாற்காலி / மேசை / ஷோகேஸ்</option>
                    <option value="ELE">ELE - AC / Fan / Board / Counting</option>
                  </select>
                </div>
                <div>
                  <label class="block font-bold mb-1">சொத்தின் பெயர் (Asset Name) *</label>
                  <input type="text" id="ams_new_name" placeholder="எ.கா: Electronic Weighing Scale" class="w-full border p-2 rounded-xl bg-white font-bold">
                </div>
                <div>
                  <label class="block font-bold mb-1">வாங்கிய விலை (Cost ₹)</label>
                  <input type="number" step="0.01" id="ams_new_cost" placeholder="0.00" class="w-full border p-2 rounded-xl bg-white font-mono">
                </div>
              </div>

              <!-- தனித்தனி Brand, Model, Serial No -->
              <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                <div>
                  <label class="block font-bold mb-1 text-indigo-950">Brand (நிறுவனம்)</label>
                  <input type="text" id="ams_new_brand" placeholder="எ.கா: Essae / Dell / Epson / Godrej" class="w-full border border-indigo-200 p-2 rounded-xl bg-white font-bold">
                </div>
                <div>
                  <label class="block font-bold mb-1 text-indigo-950">Model (மாடல் எண்)</label>
                  <input type="text" id="ams_new_model" placeholder="எ.கா: DS-252 / G15 / L3250" class="w-full border border-indigo-200 p-2 rounded-xl bg-white font-bold">
                </div>
                <div>
                  <label class="block font-bold mb-1 text-indigo-950">Serial No (வரிசை எண்)</label>
                  <input type="text" id="ams_new_serial" placeholder="Serial Number" class="w-full border border-indigo-200 p-2 rounded-xl bg-white font-mono font-bold">
                </div>
              </div>

              <!-- Asset Photo & Bill Image Upload + Dates -->
              <div class="grid grid-cols-1 sm:grid-cols-4 gap-2.5">
                <div>
                  <label class="block font-bold mb-1 text-emerald-900">📸 சொத்துப் படம் (Asset Photo)</label>
                  <input type="file" id="ams_new_photo_file" accept="image/*" onchange="window.onAmsPhotoSelected(event)" class="w-full border p-1.5 rounded-xl bg-white text-[11px]">
                </div>
                <div>
                  <label class="block font-bold mb-1 text-amber-900">🧾 பில் நகல் (Invoice / Bill)</label>
                  <input type="file" id="ams_new_bill_file" accept="image/*,.pdf" onchange="window.onAmsBillSelected(event)" class="w-full border p-1.5 rounded-xl bg-white text-[11px]">
                </div>
                <div>
                  <label class="block font-bold mb-1">வாங்கிய தேதி (Purchase Date)</label>
                  <input type="date" id="ams_new_pdate" class="w-full border p-2 rounded-xl bg-white">
                </div>
                <div>
                  <label class="block font-bold mb-1">Warranty / Renewal தேதி</label>
                  <input type="date" id="ams_new_rdate" class="w-full border p-2 rounded-xl bg-white">
                </div>
              </div>

              <div class="flex flex-wrap gap-2 items-center">
                <input type="text" id="ams_new_rem" placeholder="கூடுதல் குறிப்புகள் (Remarks)..." class="flex-1 border p-2 rounded-xl bg-white">
                <button type="button" onclick="window.submitNewAmsAssetV2()" style="background-color:#723a91;color:#fff;" class="px-6 py-2.5 rounded-xl font-black shadow cursor-pointer">💾 சொத்தைப் பதிவு செய்</button>
              </div>
            </div>

            <!-- HQ ஒப்புதலுக்கான நிலுவைக் கோரிக்கைகள் (Repair / Non-Working / Damaged / Transfer / Scrap) -->
            <div id="amsPendingApprovalsSection" class="space-y-2"></div>

            <!-- சொத்துக்கள் முழுப் பட்டியல் -->
            <div class="overflow-x-auto border-2 border-purple-100 rounded-2xl max-h-96 overflow-y-auto">
              <table class="w-full text-left text-xs">
                <thead class="bg-purple-100 text-brand-violet sticky top-0">
                  <tr>
                    <th class="p-2.5">Asset Tag ID</th>
                    <th class="p-2.5">கிளை</th>
                    <th class="p-2.5">சொத்து விவரம்</th>
                    <th class="p-2.5">Brand / Model / Serial No</th>
                    <th class="p-2.5">படம் & பில்</th>
                    <th class="p-2.5">நிலை</th>
                    <th class="p-2.5 text-right">விலை (₹)</th>
                    <th class="p-2.5">நடவடிக்கை</th>
                  </tr>
                </thead>
                <tbody id="amsAssetsMainTbody" class="divide-y divide-purple-100"></tbody>
              </table>
            </div>
          </div>
        `;
        const refTab = document.getElementById('crmHubTab') || document.getElementById('bullionHubTab') || mainDash.lastElementChild;
        if (refTab && refTab.parentElement) refTab.parentElement.appendChild(sec);
        else mainDash.appendChild(sec);
      }

      // 4 அனுமதிகளின்படி UI பகுதிகளைக் கட்டுப்படுத்துதல்
      const createSec = document.getElementById('amsCreateAssetSection');
      const btnQr = document.getElementById('btnAmsPrintQr');
      const btnA4 = document.getElementById('btnAmsPrintA4');
      const fBr = document.getElementById('ams_filter_branch');

      if (createSec) createSec.style.display = ap.createAsset ? '' : 'none';
      if (btnQr) btnQr.style.display = ap.canPrint ? '' : 'none';
      if (btnA4) btnA4.style.display = ap.canPrint ? '' : 'none';

      // கிளை யூசர் மட்டும் என்றால் (HQ Approve இல்லையெனில்) அவரது சொந்தக் கிளை மட்டுமே தெரியும்
      if (fBr && !ap.hqApprove && ap.u?.branch_id) {
        fBr.disabled = true;
      } else if (fBr) {
        fBr.disabled = false;
      }
    }

    window.onAmsPhotoSelected = function(evt) {
      compressFileToDataUrl(evt.target.files?.[0], (res) => { amsPhotoBase64 = res; });
    };
    window.onAmsBillSelected = function(evt) {
      compressFileToDataUrl(evt.target.files?.[0], (res) => { amsBillBase64 = res; });
    };

    async function populateAmsDropdowns() {
      if (!Array.isArray(branchesCache) || branchesCache.length === 0) {
        try {
          const r = await fetch('/api/admin/branches');
          const d = await r.json();
          branchesCache = d.data || [];
        } catch (e) {}
      }
      const ap = getAmsPerms();
      const opts = (branchesCache || []).map(b => `<option value="${b.id}">${b.branch_name} (${b.branch_code})</option>`).join('');

      const fSel = document.getElementById('ams_filter_branch');
      const nSel = document.getElementById('ams_new_branch');
      const rSel = document.getElementById('ams_req_to_branch');

      if (fSel && fSel.options.length === 0) {
        fSel.innerHTML = `<option value="0">அனைத்து கிளைகள் (All Branches)</option>` + opts;
        if (!ap.hqApprove && ap.u?.branch_id) fSel.value = String(ap.u.branch_id);
      }
      if (nSel && nSel.options.length === 0) {
        nSel.innerHTML = `<option value="">-- கிளை தேர்வு --</option>` + opts;
        if (!ap.hqApprove && ap.u?.branch_id) nSel.value = String(ap.u.branch_id);
      }
      if (rSel && rSel.options.length === 0) {
        rSel.innerHTML = `<option value="">-- மாற்ற வேண்டிய கிளை தேர்வு --</option>` + opts;
      }
    }

    window.submitNewAmsAssetV2 = async function() {
      const ap = getAmsPerms();
      if (!ap.createAsset) return alert("புதிய சொத்து பதிவு செய்யும் அனுமதி உங்களுக்கு இல்லை.");

      const brId = parseInt(document.getElementById('ams_new_branch')?.value) || 0;
      const cat = document.getElementById('ams_new_cat')?.value;
      const name = document.getElementById('ams_new_name')?.value.trim();
      if (!brId || !name) return alert("கிளை மற்றும் சொத்தின் பெயரை உள்ளிடவும்.");

      const res = await fetch('/api/assets/create', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          branch_id: brId,
          category_code: cat,
          asset_name: name,
          brand: document.getElementById('ams_new_brand')?.value.trim(),
          model: document.getElementById('ams_new_model')?.value.trim(),
          serial_no: document.getElementById('ams_new_serial')?.value.trim(),
          purchase_cost: parseFloat(document.getElementById('ams_new_cost')?.value) || 0,
          purchase_date: document.getElementById('ams_new_pdate')?.value || '',
          warranty_or_renewal_date: document.getElementById('ams_new_rdate')?.value || '',
          photo_url: amsPhotoBase64 || null,
          bill_url: amsBillBase64 || null,
          remarks: document.getElementById('ams_new_rem')?.value.trim(),
          staff_id: ap.u?.id || 1
        })
      });
      const out = await res.json();
      alert(res.ok ? out.message : ("❌ " + (out.detail || "பிழை")));
      if (res.ok) {
        ['ams_new_name', 'ams_new_brand', 'ams_new_model', 'ams_new_serial', 'ams_new_cost', 'ams_new_rem', 'ams_new_photo_file', 'ams_new_bill_file'].forEach(id => {
          const el = document.getElementById(id);
          if (el) el.value = '';
        });
        amsPhotoBase64 = '';
        amsBillBase64 = '';
        await window.loadAmsDashboardData();
      }
    };

    window.loadAmsDashboardData = async function() {
      ensureAmsTopTabAndPage();
      await populateAmsDropdowns();
      const ap = getAmsPerms();
      if (!ap.showTopTab) return;

      let brId = parseInt(document.getElementById('ams_filter_branch')?.value) || 0;
      if (!ap.hqApprove && ap.u?.branch_id) brId = ap.u.branch_id;

      try {
        const res = await fetch(`/api/assets/list?branch_id=${brId}&t=` + Date.now());
        const out = await res.json();
        const s = out.summary || {};
        amsAssetsCache = out.assets || [];

        document.getElementById('ams_kpi_total').innerText = s.total_count || 0;
        document.getElementById('ams_kpi_work').innerText = s.working_count || 0;
        document.getElementById('ams_kpi_issue').innerText = s.issue_count || 0;
        document.getElementById('ams_kpi_ren').innerText = s.renewal_alerts || 0;
        document.getElementById('ams_kpi_val').innerText = `₹ ${(s.total_value || 0).toLocaleString('en-IN')}`;

        // நிலுவையில் உள்ள Repair / Non-Working / Damaged / Transfer / Scrap கோரிக்கைகள்
        const appBox = document.getElementById('amsPendingApprovalsSection');
        if (appBox) {
          const pMovs = out.pending_movements || [];
          appBox.innerHTML = pMovs.map(m => `
            <div class="p-3 rounded-2xl bg-amber-50 border-2 border-amber-400 flex flex-wrap justify-between items-center gap-2">
              <div>
                <span class="px-2 py-0.5 bg-purple-900 text-yellow-300 rounded font-mono font-black">${m.asset_tag}</span>
                <b class="ml-1 text-rose-800">[${m.movement_type}]</b>
                <span> — ${m.from_branch_name} ${m.to_branch_id ? '➔ ' + m.to_branch_name : ''}</span>
                <span class="block text-[11px] text-slate-700 mt-0.5">காரணம்: <b>${m.reason || '-'}</b></span>
              </div>
              ${ap.hqApprove ? `
                <div class="flex gap-1.5">
                  <button type="button" onclick="window.decideAmsMovement(${m.id}, 'APPROVE')" style="background-color:#059669;color:#fff;" class="px-3.5 py-1.5 rounded-xl font-black cursor-pointer">✅ Approve அளி</button>
                  <button type="button" onclick="window.decideAmsMovement(${m.id}, 'REJECT')" style="background-color:#e11d48;color:#fff;" class="px-3 py-1.5 rounded-xl font-bold cursor-pointer">✕ Reject</button>
                </div>
              ` : `<span class="px-2.5 py-1 bg-amber-200 text-amber-950 rounded-xl font-bold">⏳ HQ ஒப்புதல் நிலுவையில்</span>`}
            </div>
          `).join('');
        }

        const tbody = document.getElementById('amsAssetsMainTbody');
        if (tbody) {
          tbody.innerHTML = amsAssetsCache.length === 0
            ? `<tr><td colspan="8" class="p-4 text-center text-slate-400">சொத்துக்கள் இன்னும் பதிவு செய்யப்படவில்லை</td></tr>`
            : amsAssetsCache.map(a => {
                const condBadge = a.asset_condition === 'WORKING'
                  ? 'bg-emerald-100 text-emerald-900'
                  : (a.asset_condition === 'SCRAPPED' ? 'bg-slate-200 text-slate-700' : 'bg-rose-100 text-rose-900');
                return `
                  <tr>
                    <td class="p-2.5 font-mono font-black text-brand-violet">${a.asset_tag}</td>
                    <td class="p-2.5 font-bold">${a.branch_name}</td>
                    <td class="p-2.5"><b>${a.asset_name}</b><span class="block text-[10px] text-slate-500">${a.remarks || ''}</span></td>
                    <td class="p-2.5 text-[11px]">
                      <div>Brand: <b>${a.brand || '-'}</b></div>
                      <div>Model: <b>${a.model || '-'}</b></div>
                      <div class="font-mono">S/N: <b>${a.serial_no || '-'}</b></div>
                    </td>
                    <td class="p-2.5 space-x-1">
                      ${a.photo_url ? `<button type="button" onclick="window.open('${a.photo_url}', '_blank')" class="px-2 py-0.5 bg-emerald-100 text-emerald-900 rounded font-bold cursor-pointer">📸 படம்</button>` : '<span class="text-slate-400">-</span>'}
                      ${a.bill_url ? `<button type="button" onclick="window.open('${a.bill_url}', '_blank')" class="px-2 py-0.5 bg-amber-100 text-amber-950 rounded font-bold cursor-pointer">🧾 பில்</button>` : ''}
                    </td>
                    <td class="p-2.5"><span class="px-2 py-0.5 rounded font-black text-[10px] ${condBadge}">${a.asset_condition}</span></td>
                    <td class="p-2.5 text-right font-mono font-bold">₹ ${Number(a.purchase_cost || 0).toLocaleString('en-IN')}</td>
                    <td class="p-2.5">
                      ${(ap.branchReq || ap.hqApprove) ? `
                        <button type="button" onclick="window.openAmsReqModal(${a.id}, '${a.asset_tag}')" class="px-2.5 py-1 bg-indigo-100 hover:bg-indigo-200 text-indigo-950 rounded-lg font-bold cursor-pointer">⚙️ கோரிக்கை / நிலை</button>
                      ` : '-'}
                    </td>
                  </tr>
                `;
              }).join('');
        }
      } catch (e) {}
    };

    window.openAmsReqModal = async function(assetId, tag) {
      await populateAmsDropdowns();
      document.getElementById('ams_req_asset_id').value = assetId;
      document.getElementById('amsReqModalTitle').innerText = `⚙️ ${tag} — நிலை மாற்றம் / அனுமதி கோரல்`;
      document.getElementById('ams_req_reason').value = '';
      const m = document.getElementById('amsRequestActionModal');
      m.classList.remove('hidden'); m.style.display = 'flex';
    };

    window.closeAmsReqModal = function() {
      const m = document.getElementById('amsRequestActionModal');
      if (m) { m.classList.add('hidden'); m.style.display = 'none'; }
    };

    window.submitAmsMovementRequest = async function() {
      const u = getUserObj();
      const assetId = parseInt(document.getElementById('ams_req_asset_id')?.value) || 0;
      const mType = document.getElementById('ams_req_type')?.value;
      const toBr = parseInt(document.getElementById('ams_req_to_branch')?.value) || 0;
      const reason = document.getElementById('ams_req_reason')?.value.trim();

      if (!reason) return alert("காரணத்தைக் கட்டாயம் உள்ளிடவும்.");

      const res = await fetch('/api/assets/movement/request', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ asset_id: assetId, movement_type: mType, to_branch_id: toBr, reason: reason, staff_id: u?.id || 1 })
      });
      const out = await res.json();
      alert(res.ok ? out.message : ("❌ " + (out.detail || "பிழை")));
      if (res.ok) {
        window.closeAmsReqModal();
        await window.loadAmsDashboardData();
      }
    };

    window.decideAmsMovement = async function(movId, decision) {
      const u = getUserObj();
      const res = await fetch(`/api/assets/movement/${movId}/decide`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ decision: decision, approver_id: u?.id || 1 })
      });
      const out = await res.json();
      alert(res.ok ? out.message : ("❌ " + out.detail));
      if (res.ok) await window.loadAmsDashboardData();
    };

    // பிரிண்ட் வசதிகள் (QR Sticker Print & A4 Register Print)
    window.openAmsQrStickerPrint = function() {
      if (!amsAssetsCache.length) return alert("அச்சிடுவதற்குச் சொத்துக்கள் இல்லை.");
      document.getElementById('amsPrintTitle').innerText = "🏷️ Muthusise Gold — Asset QR Stickers";
      document.getElementById('amsPrintBodyArea').innerHTML = `
        <div class="grid grid-cols-2 sm:grid-cols-3 gap-3">
          ${amsAssetsCache.map(a => {
            const qr = encodeURIComponent(`MUTHUSISE GOLD | ${a.asset_tag} | ${a.asset_name} | ${a.branch_name}`);
            return `
              <div class="border-2 border-slate-900 rounded-xl p-2.5 flex items-center gap-2.5 bg-white">
                <img src="https://api.qrserver.com/v1/create-qr-code/?size=90x90&data=${qr}" class="w-16 h-16 border p-0.5">
                <div class="text-[10px] leading-tight">
                  <div class="font-black text-brand-violet">MUTHUSISE GOLD</div>
                  <div class="font-mono font-black text-xs text-slate-950 my-0.5">${a.asset_tag}</div>
                  <div class="font-bold">${a.asset_name}</div>
                  <div class="text-slate-600">${a.branch_name}</div>
                </div>
              </div>
            `;
          }).join('')}
        </div>
      `;
      const m = document.getElementById('amsPrintModal');
      m.classList.remove('hidden'); m.style.display = 'flex';
    };

    window.openAmsA4RegisterPrint = function() {
      if (!amsAssetsCache.length) return alert("அச்சிடுவதற்குச் சொத்துக்கள் இல்லை.");
      document.getElementById('amsPrintTitle').innerText = "🖨️ Muthusise Gold — Fixed Asset Custody Register (A4)";
      document.getElementById('amsPrintBodyArea').innerHTML = `
        <div class="border-2 border-slate-800 p-4 rounded-xl space-y-3 bg-white">
          <div class="text-center border-b-2 border-slate-800 pb-2">
            <h2 class="text-base font-black text-brand-violet">MUTHUSISE GOLD PRODUCT PRIVATE LIMITED — FIXED ASSET REGISTER</h2>
            <p class="text-[11px]">அச்சிடப்பட்ட தேதி: ${new Date().toLocaleDateString('en-IN')}</p>
          </div>
          <table class="w-full text-left border-collapse border border-slate-400 text-[11px]">
            <thead>
              <tr class="bg-slate-100">
                <th class="border border-slate-400 p-1.5">Tag ID</th>
                <th class="border border-slate-400 p-1.5">கிளை</th>
                <th class="border border-slate-400 p-1.5">பொருள்</th>
                <th class="border border-slate-400 p-1.5">Brand / Model / Serial</th>
                <th class="border border-slate-400 p-1.5">நிலை</th>
                <th class="border border-slate-400 p-1.5 text-right">விலை (₹)</th>
              </tr>
            </thead>
            <tbody>
              ${amsAssetsCache.map(a => `
                <tr>
                  <td class="border border-slate-400 p-1.5 font-mono font-bold">${a.asset_tag}</td>
                  <td class="border border-slate-400 p-1.5">${a.branch_name}</td>
                  <td class="border border-slate-400 p-1.5 font-bold">${a.asset_name}</td>
                  <td class="border border-slate-400 p-1.5">${a.brand || '-'} / ${a.model || '-'} / ${a.serial_no || '-'}</td>
                  <td class="border border-slate-400 p-1.5">${a.asset_condition}</td>
                  <td class="border border-slate-400 p-1.5 text-right font-mono">${Number(a.purchase_cost || 0).toLocaleString('en-IN')}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
          <div class="pt-6 grid grid-cols-2 gap-4 text-center font-bold">
            <div>___________________________<br>Branch Manager / Incharge Signature</div>
            <div>___________________________<br>Admin / Internal Auditor Signature</div>
          </div>
        </div>
      `;
      const m = document.getElementById('amsPrintModal');
      m.classList.remove('hidden'); m.style.display = 'flex';
    };

    window.closeAmsPrintModal = function() {
      const m = document.getElementById('amsPrintModal');
      if (m) { m.classList.add('hidden'); m.style.display = 'none'; }
    };

    window.triggerAmsWindowPrint = function() {
      document.body.classList.add('printing-ams-sheet');
      window.print();
      setTimeout(() => document.body.classList.remove('printing-ams-sheet'), 500);
    };

    // switchTab உடன் 'amsHubTab'-ஐ இணைத்தல்
    const prevSwitchForAms = window.switchTab;
    window.switchTab = function(tabId) {
      ensureAmsTopTabAndPage();
      const amsEl = document.getElementById('amsHubTab');
      if (amsEl) {
        if (tabId === 'amsHubTab') {
          ['counterTab', 'hqApprovalTab', 'adminPanelTab', 'internalAuditTab', 'misTab', 'bullionHubTab', 'crmHubTab'].forEach(id => {
            const el = document.getElementById(id);
            if (el) { el.classList.add('hidden'); el.style.setProperty('display', 'none', 'important'); }
          });
          amsEl.classList.remove('hidden');
          amsEl.style.setProperty('display', 'block', 'important');
          window.loadAmsDashboardData();
        } else {
          amsEl.classList.add('hidden');
          amsEl.style.setProperty('display', 'none', 'important');
          if (typeof prevSwitchForAms === 'function') prevSwitchForAms.apply(this, arguments);
        }
      } else if (typeof prevSwitchForAms === 'function') {
        prevSwitchForAms.apply(this, arguments);
      }

      const navBox = document.getElementById('navButtonsContainer');
      if (navBox) {
        navBox.querySelectorAll('button').forEach(btn => {
          if (btn.id && btn.id.startsWith('btn_')) {
            const active = (btn.id === `btn_${tabId}`);
            btn.className = active
              ? 'px-3.5 py-1.5 text-xs font-black rounded-xl brand-gradient-gold-btn border border-yellow-400 shadow cursor-pointer'
              : 'px-3.5 py-1.5 text-xs font-bold rounded-xl bg-purple-900 bg-opacity-40 text-purple-100 hover:bg-opacity-60 border border-purple-400 cursor-pointer';
          }
        });
      }
    };

    setInterval(ensureAmsTopTabAndPage, 950);
    setTimeout(ensureAmsTopTabAndPage, 350);
  })();

// ===== Extracted from index.html (Lines 19666 - 19898) =====
  (function initCompleteLoansLightweight() {
    if (window._completeLoansLightweightReady) return;
    window._completeLoansLightweightReady = true;

    let detectedCustId = null;
    let activeLoansFullList = [];
    let closedLoansFullList = [];
    let currentLoanTabMode = 'ACTIVE';

    const nativeFetch = window.fetch;
    window.fetch = async function(resource, config) {
      const urlStr = typeof resource === 'string' ? resource : (resource && resource.url ? resource.url : '');
      const resp = await nativeFetch.apply(this, arguments);
      try {
        const m = urlStr.match(/\/api\/customer\/(\d+)\//);
        if (m && m[1]) {
          const cid = parseInt(m[1], 10);
          if (cid > 0 && cid !== detectedCustId) {
            detectedCustId = cid;
            currentLoanTabMode = 'ACTIVE';
            loadClosedLoansForCust(cid);
          }
          if (urlStr.includes('/active-loans')) {
            const clone = resp.clone();
            clone.json().then(d => {
              if (d && Array.isArray(d.data)) {
                activeLoansFullList = d.data;
                setTimeout(() => { enhanceCounterActiveLoanCards(); syncLoansHeaderBar(); }, 120);
              }
            }).catch(() => {});
          }
        }
      } catch (e) {}
      return resp;
    };

    async function loadClosedLoansForCust(cid) {
      closedLoansFullList = [];
      try {
        const res = await nativeFetch(`/api/customer/${cid}/closed-loans`);
        if (res.ok) {
          const out = await res.json();
          closedLoansFullList = out.data || [];
        }
      } catch (e) {}
      syncLoansHeaderBar();
    }

    function enhanceCounterActiveLoanCards() {
      const counterTab = document.getElementById('counterTab');
      if (!counterTab || counterTab.classList.contains('hidden') || !activeLoansFullList.length) return;
      const loanMap = {};
      activeLoansFullList.forEach(ln => {
        if (ln.loan_no) loanMap[String(ln.loan_no).trim()] = ln;
      });

      const candidates = counterTab.querySelectorAll('b, strong, span');
      for (const el of candidates) {
        if (el.children.length > 0) continue;
        const txt = (el.textContent || '').trim();
        const ln = loanMap[txt];
        if (!ln) continue;

        const card = el.closest('.rounded-2xl, .border, .bg-white');
        if (!card || card.dataset.ornEnhanced === '1') continue;

        const items = Array.isArray(ln.mg_gold_loan_items) ? ln.mg_gold_loan_items : [];
        let ornSummary = '-';
        if (items.length > 0) {
          ornSummary = items.map(it => {
            const p = it.audited_purity || it.purity || '22CT';
            const w = Number(it.audited_net_weight || it.net_weight || 0).toFixed(3);
            const c = it.item_count || 1;
            return `${it.item_type || 'Gold'} (${c}) - ${w}g [${p}]`;
          }).join(', ');
        } else if (ln.total_net_weight) {
          ornSummary = `Net Wt: ${Number(ln.total_net_weight).toFixed(3)}g`;
        }

        const walk = document.createTreeWalker(card, NodeFilter.SHOW_TEXT, null, false);
        let node;
        while ((node = walk.nextNode())) {
          const val = node.nodeValue || '';
          if (val.trim() === '-' && node.parentElement) {
            const prevText = (node.parentElement.previousElementSibling?.textContent || '');
            if (prevText.includes('Ornaments')) {
              node.nodeValue = ornSummary;
              card.dataset.ornEnhanced = '1';
              break;
            }
          }
          if (val.includes('Ornaments:') && val.trim().endsWith('-')) {
            node.nodeValue = val.replace(/-\s*$/, ornSummary);
            card.dataset.ornEnhanced = '1';
            break;
          }
        }
      }
    }

    window.switchVisitLoanTabMode = function(mode) {
      currentLoanTabMode = mode;
      syncLoansHeaderBar();
    };

    function findActiveGoldLoansSection() {
      const counterTab = document.getElementById('counterTab');
      if (!counterTab || counterTab.classList.contains('hidden')) return null;
      const allEls = counterTab.querySelectorAll('h2, h3, h4, div, span');
      for (const el of allEls) {
        if (el.offsetParent === null || el.closest('button')) continue;
        const txt = (el.textContent || '').trim();
        if (txt === 'Active Gold Loans' || txt === '📋 Active Gold Loans' || txt.startsWith('Active Gold Loans')) {
          const card = el.closest('.bg-white, .rounded-3xl, .rounded-2xl');
          if (card && card.offsetWidth > 450) return { headerEl: el, cardEl: card };
        }
      }
      return null;
    }

    function syncLoansHeaderBar() {
      const found = findActiveGoldLoansSection();
      if (!found) return;

      const { headerEl, cardEl } = found;
      const activeCnt = activeLoansFullList.length;
      const closedCnt = closedLoansFullList.length;
      const totalCnt = activeCnt + closedCnt;

      let bar = document.getElementById('cleanLoansSwitchBar');
      if (!bar) {
        const headerRow = headerEl.parentElement;
        if (headerRow) {
          headerRow.style.display = 'flex';
          headerRow.style.flexWrap = 'wrap';
          headerRow.style.alignItems = 'center';
          headerRow.style.justifyContent = 'space-between';
          headerRow.style.gap = '10px';
        }
        bar = document.createElement('div');
        bar.id = 'cleanLoansSwitchBar';
        bar.style.display = 'inline-flex';
        bar.style.flexWrap = 'wrap';
        bar.style.alignItems = 'center';
        bar.style.gap = '8px';
        headerEl.insertAdjacentElement('afterend', bar);
      }

      const activeBtnStyle = currentLoanTabMode === 'ACTIVE'
        ? 'background-color:#723a91; color:#ffffff; border:1.5px solid #723a91;'
        : 'background-color:#f8fafc; color:#334155; border:1.5px solid #cbd5e1;';

      const closedBtnStyle = currentLoanTabMode === 'CLOSED'
        ? 'background-color:#723a91; color:#fef08a; border:1.5px solid #d4af37;'
        : 'background-color:#f8fafc; color:#334155; border:1.5px solid #cbd5e1;';

      bar.innerHTML = `
        <span style="background-color:#f3e8ff; color:#581c87; border:1px solid #d8b4fe;" class="px-3 py-1 rounded-xl text-xs font-black">
          📊 மொத்த கடன்கள் (Total Loans): ${totalCnt}
        </span>
        <button type="button" onclick="window.switchVisitLoanTabMode('ACTIVE')" style="${activeBtnStyle}" class="px-3.5 py-1.5 rounded-xl text-xs font-extrabold cursor-pointer">
          🟢 நடப்பு கடன்கள் / Active (${activeCnt})
        </button>
        <button type="button" onclick="window.switchVisitLoanTabMode('CLOSED')" style="${closedBtnStyle}" class="px-3.5 py-1.5 rounded-xl text-xs font-extrabold cursor-pointer">
          📜 முடித்த கடன்கள் / Closed Loans (${closedCnt})
        </button>
      `;

      const headerRow = headerEl.parentElement;
      const siblingPanels = Array.from(cardEl.children).filter(ch => ch !== headerRow && ch.id !== 'cleanClosedLoansTableWrap');

      let closedWrap = document.getElementById('cleanClosedLoansTableWrap');
      if (!closedWrap) {
        closedWrap = document.createElement('div');
        closedWrap.id = 'cleanClosedLoansTableWrap';
        closedWrap.className = 'mt-3';
        cardEl.appendChild(closedWrap);
      }

      if (currentLoanTabMode === 'ACTIVE') {
        siblingPanels.forEach(el => { el.style.display = ''; });
        closedWrap.style.display = 'none';
      } else {
        siblingPanels.forEach(el => { el.style.display = 'none'; });
        closedWrap.style.display = 'block';

        if (!closedLoansFullList.length) {
          closedWrap.innerHTML = `
            <div style="background-color:#f8fafc; border:1.5px dashed #cbd5e1;" class="p-6 rounded-2xl text-center text-slate-600 font-bold text-xs">
              இந்த வாடிக்கையாளருக்கு முடித்த கடன்கள் (Closed Loans) எதுவும் இல்லை.
            </div>
          `;
        } else {
          closedWrap.innerHTML = `
            <div class="overflow-x-auto border-2 border-purple-200 rounded-2xl">
              <table class="w-full text-left text-xs">
                <thead style="background-color:#723a91; color:#ffffff;">
                  <tr>
                    <th class="p-3">கடன் எண் (Loan No)</th>
                    <th class="p-3">திட்டம் (Scheme)</th>
                    <th class="p-3">அடகு தேதி</th>
                    <th class="p-3">முடித்த தேதி (Closed Date)</th>
                    <th class="p-3 text-right">மொத்த எடை (g)</th>
                    <th class="p-3 text-right">நிகர எடை (g)</th>
                    <th class="p-3 text-right">கடன் தொகை (₹)</th>
                    <th class="p-3 text-center">நிலை (Status)</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-purple-100 bg-white">
                  ${closedLoansFullList.map(c => `
                    <tr class="hover:bg-purple-50/50">
                      <td class="p-3 font-mono font-black text-slate-900">${c.loan_no || '-'}</td>
                      <td class="p-3 font-bold text-slate-800">${c.scheme_name || '-'}</td>
                      <td class="p-3 font-mono text-slate-700">${c.transaction_date || '-'}</td>
                      <td class="p-3 font-mono font-extrabold text-emerald-700">${c.closed_date || '-'}</td>
                      <td class="p-3 text-right font-mono">${Number(c.total_gross_weight || 0).toFixed(3)}</td>
                      <td class="p-3 text-right font-mono font-bold">${Number(c.total_net_weight || 0).toFixed(3)}</td>
                      <td class="p-3 text-right font-mono font-black text-slate-900">₹${Math.round(c.loan_amount || 0).toLocaleString('en-IN')}</td>
                      <td class="p-3 text-center">
                        <span style="background-color:#dcfce7; color:#14532d; border:1px solid #86efac;" class="px-2.5 py-0.5 rounded-lg font-black text-[11px]">${c.status}</span>
                      </td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          `;
        }
      }
    }
  })();

// ===== Extracted from index.html (Lines 19899 - 20038) =====
  (function initDirectDeviationToCartBridge() {
    if (window._directDevCartBridgeReady) return;
    window._directDevCartBridgeReady = true;

    let currentCustId = null;
    let activeDeviations = [];

    const origFetch = window.fetch;
    window.fetch = async function(input, init) {
      const url = typeof input === 'string' ? input : (input && input.url ? input.url : '');
      const resp = await origFetch.apply(this, arguments);
      try {
        const m = url.match(/\/api\/customer\/(\d+)\//);
        if (m && m[1]) {
          currentCustId = parseInt(m[1], 10);
          pollCustomerDeviations();
        }
        if (url.includes('/api/loan/request-deviation')) {
          setTimeout(pollCustomerDeviations, 500);
        }
      } catch (e) {}
      return resp;
    };

    async function pollCustomerDeviations() {
      if (!currentCustId) return;
      try {
        const res = await origFetch(`/api/customer/${currentCustId}/approved-deviations?t=` + Date.now());
        if (res.ok) {
          const out = await res.json();
          activeDeviations = out.data || [];
          renderDeviationBanner();
        }
      } catch (e) {}
    }

    window.pushApprovedDeviationDirectToCart = function(devId) {
      const dev = activeDeviations.find(x => x.id === devId);
      if (!dev) return;

      const approvedAmt = parseFloat(dev.approved_loan_amount || dev.requested_loan_amount || 0);
      const loanNo = (dev.loan_no || '').trim();
      const ornaments = Array.isArray(dev.ornaments_json) ? dev.ornaments_json : [];

      // படிவத்தில் உள்ள உள்ளீடுகளை நிரப்பி நேரடியாக கார்ட்டில் சேர்த்தல்
      const amtInput = document.getElementById('pawn_loan_amount') || document.getElementById('loan_amount');
      if (amtInput) amtInput.value = approvedAmt;

      // ஏற்கனவே கார்ட்டில் சேர்க்கப்பட்டிருந்தால் இரட்டிப்பதைத் தடுத்தல்
      if (typeof cartItems !== 'undefined' && Array.isArray(cartItems)) {
        const alreadyInCart = cartItems.some(it => (it.loan_no && it.loan_no === loanNo) || it.deviation_id === dev.id);
        if (alreadyInCart) {
          alert("✅ இந்தக் கடன் ஏற்கனவே பரிவர்த்தனை கூடையில் உள்ளது!");
          return;
        }

        cartItems.push({
          is_new_pawn: true,
          deviation_id: dev.id,
          loan_no: loanNo,
          title: `நகைக்கடன் (${loanNo || 'HQ LTV Approved'})`,
          details: `HQ LTV Approved | திட்டம்: ${dev.scheme_name || ''} | நிகர எடை: ${parseFloat(dev.total_net_weight || 0).toFixed(3)}g`,
          debit: approvedAmt,
          credit: 0,
          pawn_meta: {
            loan_no: loanNo,
            scheme_name: dev.scheme_name || '',
            total_gross_weight: parseFloat(dev.total_gross_weight || 0),
            total_net_weight: parseFloat(dev.total_net_weight || 0),
            loan_amount: approvedAmt,
            charges_amount: 0,
            ornament_photo: dev.ornament_photo || null,
            items: ornaments
          }
        });

        if (typeof window.renderCart === 'function') window.renderCart();
        else if (typeof window.updateCartUI === 'function') window.updateCartUI();

        activeDeviations = activeDeviations.filter(x => x.id !== dev.id);
        renderDeviationBanner();
        alert(`🎉 HQ ஒப்புதல் பெற்ற ₹${approvedAmt.toLocaleString('en-IN')} நகைக்கடன் (${loanNo}) நேரடியாகப் பரிவர்த்தனை கூடையில் சேர்க்கப்பட்டது!`);
      } else {
        // Fallback: படிவத்தின் Add to Cart பொத்தானை LTV சரிபார்ப்பைத் தாண்டி இயக்குதல்
        window._bypassLtvDeviationCheck = approvedAmt;
        const addBtn = Array.from(document.querySelectorAll('button')).find(b => (b.textContent || '').includes('கூடையில் சேர்') || (b.textContent || '').includes('Add to Cart'));
        if (addBtn) addBtn.click();
      }
    };

    function renderDeviationBanner() {
      let box = document.getElementById('hqApprovedDeviationLiveBanner');
      if (!activeDeviations.length) {
        if (box) box.remove();
        return;
      }

      const targetParent = document.getElementById('counterTab') || document.body;
      if (!box) {
        box = document.createElement('div');
        box.id = 'hqApprovedDeviationLiveBanner';
        box.className = 'my-2 space-y-2';
        const firstCard = targetParent.querySelector('.bg-white, .rounded-3xl');
        if (firstCard && firstCard.parentNode) firstCard.parentNode.insertBefore(box, firstCard.nextSibling);
      }

      box.innerHTML = activeDeviations.map(d => {
        const isApp = d.status === 'APPROVED';
        const appAmt = parseFloat(d.approved_loan_amount || d.requested_loan_amount || 0);
        return isApp ? `
          <div style="background-color:#ecfdf5; border:2px solid #059669;" class="p-3 rounded-2xl flex flex-wrap items-center justify-between gap-2 shadow-sm">
            <div>
              <span style="color:#065f46;" class="font-black text-xs">✅ HQ LTV Deviation ஒப்புதல் கிடைத்துவிட்டது! (${d.loan_no || 'New Loan'})</span>
              <span class="block text-[11px] font-bold text-slate-700">அனுமதிக்கப்பட்ட கடன் தொகை: <b>₹${appAmt.toLocaleString('en-IN')}</b> (${d.scheme_name || ''})</span>
            </div>
            <button type="button" onclick="window.pushApprovedDeviationDirectToCart(${d.id})" style="background-color:#059669; color:#ffffff;" class="px-4 py-2 rounded-xl font-black text-xs cursor-pointer shadow">
              🛒 நேரடியாகக் கூடையில் சேர் (Add to Cart)
            </button>
          </div>
        ` : `
          <div style="background-color:#fffbeb; border:1.5px solid #f59e0b;" class="p-2.5 rounded-2xl flex flex-wrap items-center justify-between gap-2">
            <span style="color:#78350f;" class="font-extrabold text-xs">⏳ LTV Deviation ஒப்புதல் நிலுவையில் உள்ளது (${d.loan_no || ''}) — கோரிய தொகை: ₹${parseFloat(d.requested_loan_amount || 0).toLocaleString('en-IN')}</span>
            <button type="button" onclick="window.pollCustomerDeviations && window.pollCustomerDeviations()" style="background-color:#fef3c7; color:#78350f; border:1px solid #f59e0b;" class="px-3 py-1 rounded-xl font-bold text-[11px] cursor-pointer">🔄 நிலை சரிபார்</button>
          </div>
        `;
      }).join('');
    }

    setInterval(() => {
      const gCust = window.selectedCustomer || window.currentCustomer || window.activeCustomer;
      if (gCust && gCust.id && currentCustId !== gCust.id) {
        currentCustId = gCust.id;
      }
      if (currentCustId && activeDeviations.some(x => x.status === 'PENDING')) {
        pollCustomerDeviations();
      }
    }, 4000);
  })();

// ===== Extracted from index.html (Lines 20040 - 20364) =====
  (function initUnifiedRmsCounterAndModalV7() {
    if (window._unifiedRmsCounterV7Ready) return;
    window._unifiedRmsCounterV7Ready = true;

    let loanRmsDataMap = {};

    const origFetch = window.fetch;
    window.fetch = async function(resource, config) {
      const urlStr = typeof resource === 'string' ? resource : (resource && resource.url ? resource.url : '');
      const resp = await origFetch.apply(this, arguments);
      try {
        if (urlStr.includes('/api/customer/') && urlStr.includes('/active-loans')) {
          resp.clone().json().then(d => {
            if (d && Array.isArray(d.data)) {
              d.data.forEach(ln => {
                if (ln && ln.rms_info) {
                  if (ln.id) loanRmsDataMap[ln.id] = ln.rms_info;
                  if (ln.loan_no) loanRmsDataMap[String(ln.loan_no).trim()] = ln.rms_info;
                }
              });
              setTimeout(syncActiveCardsSteady, 80);
            }
          }).catch(() => {});
        }
      } catch (e) {}
      return resp;
    };

    function isValid12HrApproval(info) {
      if (!info) return false;
      if (String(info.release_req_status || '').toUpperCase() !== 'APPROVED') return false;
      if (info.release_12h_valid === false) return false;
      if (info.release_approved_at) {
        const dt = new Date(info.release_approved_at);
        if (!isNaN(dt.getTime())) {
          const diffHours = (Date.now() - dt.getTime()) / (1000 * 60 * 60);
          return diffHours >= 0 && diffHours <= 12.0;
        }
      }
      return Boolean(info.release_12h_valid);
    }

    // 1. துடிப்பு (Flicker) இல்லாமல் நிலையான பேட்ஜ் & பொத்தான் பூட்டுதல்
    function syncActiveCardsSteady() {
      const container = document.getElementById('activeLoansListContainer');
      if (!container) return;

      // தவறுதலாக 'Active Loans' மெனு பட்டனுக்குள் ஏதேனும் எச்சரிக்கை இருந்தால் நீக்குதல்
      const qBtn = document.getElementById('qbtn_active_loans');
      if (qBtn) {
        qBtn.querySelectorAll('.rms-12hr-charge-banner, .visit-rms-sync-badge').forEach(x => x.remove());
      }

      const cards = Array.from(container.children);
      cards.forEach(card => {
        if (card.dataset.isAuctioned === '1') return;
        const noEl = card.querySelector('.font-mono');
        if (!noEl) return;
        const lno = (noEl.textContent || '').trim();
        const info = loanRmsDataMap[lno];
        if (!info) return;

        card.querySelectorAll('.visit-rms-sync-badge').forEach(x => x.remove());

        const st = String(info.stage || 'NORMAL').toUpperCase();
        const valid12h = isValid12HrApproval(info);
        const hoursLeft = info.release_hours_left ? `${info.release_hours_left}h` : '12h';
        const isAuctionLockedStage = (st === 'AUCTION' || st === 'READY_FOR_AUCTION');

        card.querySelectorAll('button').forEach(btn => {
          const bt = (btn.textContent || '').trim();
          if (bt.includes('Interest') || bt.includes('Part Principal') || bt.includes('Close Loan')) {
            if (isAuctionLockedStage && !valid12h) {
              btn.disabled = true;
              btn.style.opacity = '0.45';
              btn.style.cursor = 'not-allowed';
            } else {
              btn.disabled = false;
              btn.style.opacity = '1';
              btn.style.cursor = 'pointer';
            }
          }
        });

        let box = card.querySelector('.rms-12hr-charge-banner');
        const shouldShow = isAuctionLockedStage || valid12h || String(info.release_req_status || '').toUpperCase() === 'EXPIRED';

        if (!shouldShow) {
          if (box) box.remove();
          return;
        }

        let desiredHtml = '';
        let desiredStyle = '';
        if (valid12h) {
          desiredStyle = 'background-color:#ecfdf5; border:1.5px solid #10b981; color:#065f46;';
          desiredHtml = `<div>🔓 HQ Release Approved (வேலிடிட்டி: <b>${hoursLeft}</b> / 12 மணி நேரம்)</div>`;
        } else {
          const expText = String(info.release_req_status || '').toUpperCase() === 'EXPIRED'
            ? '⏰ 12 மணி நேர HQ அனுமதி காலாவதியாகிவிட்டது! மீண்டும் RMS-ல் HQ அனுமதி பெறவும்.'
            : '🔒 ஏல பாக்கெட் — வட்டி / பகுதி அசல் / கடன் முடிப்பு பூட்டப்பட்டுள்ளது! RMS-ல் HQ அனுமதி பெற்ற பின்னரே திறக்கும்.';
          desiredStyle = 'background-color:#fef2f2; border:1.5px solid #f87171; color:#991b1b;';
          desiredHtml = `
            <div>🔥 RMS நிலை: <b>${st}</b> ${info.scheduled_auction_date ? `| ஏலத் தேதி: <b>${info.scheduled_auction_date}</b>` : ''}</div>
            <div>${expText}</div>
          `;
        }

        if (!box) {
          box = document.createElement('div');
          box.className = 'rms-12hr-charge-banner my-1.5 p-2 rounded-xl text-[10.5px] font-bold space-y-0.5';
          noEl.parentElement.insertAdjacentElement('afterend', box);
        }
        if (box.innerHTML !== desiredHtml) {
          box.style.cssText = desiredStyle;
          box.innerHTML = desiredHtml;
        }
      });
    }

    // 2. சாரளத்தில் உள்ள 5 Input பெட்டிகளில் பீனல் & நோட்டீஸ் கட்டணத்தைச் சேர்த்துப் பூட்டுதல்
    function findModal5Inputs() {
      const allVisibleInputs = Array.from(document.querySelectorAll('input')).filter(i => i.offsetParent !== null && i.type !== 'hidden');
      let intInp = null, rebInp = null, othInp = null, aucInp = null, priInp = null;

      for (const inp of allVisibleInputs) {
        const containerText = (inp.closest('div')?.parentElement?.innerText || inp.parentElement?.innerText || '').trim();
        if (containerText.includes('1.') && containerText.includes('செலுத்தும் வட்டி')) intInp = inp;
        else if (containerText.includes('2.') && containerText.includes('தள்ளுபடி')) rebInp = inp;
        else if (containerText.includes('3.') && containerText.includes('இதர கட்டணம்')) othInp = inp;
        else if (containerText.includes('4.') && (containerText.includes('தகவல்') || containerText.includes('ஏல கட்டணம்'))) aucInp = inp;
        else if (containerText.includes('5.') && containerText.includes('குறைக்கும் அசல்')) priInp = inp;
      }

      if (!othInp && allVisibleInputs.length >= 5) {
        const last5 = allVisibleInputs.slice(-5);
        intInp = last5[0];
        rebInp = last5[1];
        othInp = last5[2];
        aucInp = last5[3];
        priInp = last5[4];
      }
      return { intInp, rebInp, othInp, aucInp, priInp };
    }

    function applyHqChargesInsideModal() {
      const repModal = document.getElementById('loanRepaymentModal');
      if (!repModal || repModal.classList.contains('hidden')) return;
      const modalText = repModal.innerText || '';
      const m = modalText.match(/கடன் எண்:\s*([A-Z0-9\/_-]+)/i);
      if (!m || !m[1]) return;

      const lno = m[1].trim();
      const info = loanRmsDataMap[lno];
      if (!info || !isValid12HrApproval(info)) return;

      const penal = Number(info.hq_penal_interest || 0);
      const noticeChg = Number(info.hq_notice_charge || 0);
      if (penal <= 0 && noticeChg <= 0) return;

      const { intInp, rebInp, othInp, aucInp, priInp } = findModal5Inputs();
      if (!othInp || !aucInp) return;

      if (othInp.dataset.baseOrigVal === undefined) {
        othInp.dataset.baseOrigVal = String(Number(othInp.value || 0));
      }
      if (aucInp.dataset.baseOrigVal === undefined) {
        aucInp.dataset.baseOrigVal = String(Number(aucInp.value || 0));
      }

      const expectedOth = Number(othInp.dataset.baseOrigVal) + penal;
      const expectedAuc = Number(aucInp.dataset.baseOrigVal) + noticeChg;

      if (Number(othInp.value || 0) !== expectedOth) {
        othInp.value = expectedOth;
        othInp.readOnly = true;
        othInp.style.backgroundColor = '#ecfdf5';
        othInp.style.borderColor = '#10b981';
        othInp.style.color = '#065f46';
        othInp.style.fontWeight = '900';
        othInp.dispatchEvent(new Event('input', { bubbles: true }));
        othInp.dispatchEvent(new Event('change', { bubbles: true }));
      }

      if (Number(aucInp.value || 0) !== expectedAuc) {
        aucInp.value = expectedAuc;
        aucInp.readOnly = true;
        aucInp.style.backgroundColor = '#ecfdf5';
        aucInp.style.borderColor = '#10b981';
        aucInp.style.color = '#065f46';
        aucInp.style.fontWeight = '900';
        aucInp.dispatchEvent(new Event('input', { bubbles: true }));
        aucInp.dispatchEvent(new Event('change', { bubbles: true }));
      }

      if (intInp && priInp) {
        const vInt = Number(intInp.value || 0);
        const vReb = Number(rebInp?.value || 0);
        const vOth = Number(othInp.value || 0);
        const vAuc = Number(aucInp.value || 0);
        const vPri = Number(priInp.value || 0);
        const exactTotal = Math.max(0, vInt - vReb) + vOth + vAuc + vPri;

        const badges = Array.from(document.querySelectorAll('span, div, b')).filter(el =>
          el.offsetParent !== null &&
          el.children.length === 0 &&
          (el.textContent || '').trim().startsWith('₹') &&
          el.closest('div')?.innerText?.includes('கூடையில் சேரும் நிகர வரவு')
        );
        if (badges.length) {
          badges[badges.length - 1].textContent = `₹ ${exactTotal.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
        }
      }
    }

    // 3. RMS நடவடிக்கை சாரளத்தில் 'scheduled_auction_date' உள்ளிடும் வசதி
    const origOpenModal = window.openRmsLoanActionModal;
    window.openRmsLoanActionModal = function(loanId) {
      if (typeof origOpenModal === 'function') origOpenModal(loanId);

      const loans = window._rmsLatestLoans || [];
      const ln = loans.find(x => x.loan_id === loanId);
      const body = document.getElementById('rmsActionModalBody');
      if (!body || document.getElementById('rmsDirectAuctionDateBox')) return;

      const box = document.createElement('div');
      box.id = 'rmsDirectAuctionDateBox';
      box.style.cssText = 'background-color:#fef2f2; border:1.5px solid #f87171;';
      box.className = 'p-3 rounded-2xl space-y-2 mt-2';
      box.innerHTML = `
        <div style="color:#991b1b;" class="font-black text-xs">🔥 ஏலத் தேதி நிர்ணயம் (Set Scheduled Auction Date — AUCTION)</div>
        <div class="flex flex-wrap items-center gap-2">
          <input type="date" id="rms_direct_auct_date" value="${ln?.scheduled_auction_date ? String(ln.scheduled_auction_date).slice(0, 10) : ''}" class="border border-rose-300 p-1.5 rounded-xl bg-white font-mono text-xs text-slate-900">
          <button type="button" onclick="window.saveRmsScheduledAuctionDate(${loanId})" style="background-color:#dc2626; color:#ffffff;" class="px-3.5 py-1.5 rounded-xl font-black text-xs cursor-pointer shadow">
            🔥 ஏலத் தேதியைச் சேமி (Set Auction)
          </button>
        </div>
      `;
      body.prepend(box);
    };

    window.saveRmsScheduledAuctionDate = async function(loanId) {
      const dtVal = document.getElementById('rms_direct_auct_date')?.value || '';
      if (!dtVal) {
        alert("ஏலத் தேதியைத் தேர்வு செய்யவும்!");
        return;
      }
      try {
        const res = await origFetch(`/api/rms/loan/${loanId}/set-auction-date`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ scheduled_auction_date: dtVal })
        });
        const out = await res.json();
        alert(res.ok ? out.message : ("❌ " + (out.detail || "பிழை")));
        if (res.ok) {
          if (typeof window.closeRmsActionModal === 'function') window.closeRmsActionModal();
          if (typeof window.loadRmsLiveData === 'function') await window.loadRmsLiveData();
        }
      } catch (e) {
        alert("❌ ஏலத் தேதியைச் சேமிப்பதில் பிழை ஏற்பட்டது.");
      }
    };

    // 4. பூட்டப்பட்ட பொத்தான்களை கிளிக் செய்தால் தடுத்தல்
    document.addEventListener('click', function(ev) {
      const btn = ev.target.closest('button');
      if (!btn) return;
      const bText = (btn.textContent || '').trim();

      if (bText.includes('Undo') || bText.includes('Interest') || bText.includes('Part Principal') || bText.includes('Close Loan')) {
        setTimeout(applyHqChargesInsideModal, 80);
        setTimeout(applyHqChargesInsideModal, 250);
      }

      if (bText.includes('Interest') || bText.includes('Part Principal') || bText.includes('Close Loan')) {
        const card = btn.closest('.rounded-2xl, .border, .bg-white');
        if (card) {
          for (const el of card.querySelectorAll('b, strong, span, div')) {
            const info = loanRmsDataMap[(el.textContent || '').trim()];
            if (info) {
              const st = String(info.stage || '').toUpperCase();
              if ((st === 'AUCTION' || st === 'READY_FOR_AUCTION') && !isValid12HrApproval(info)) {
                ev.preventDefault();
                ev.stopPropagation();
                ev.stopImmediatePropagation();
                alert(`🔒 இந்தக் கடன் '${st}' நிலையில் உள்ளது!\n\nRMS-ல் தலைமையக (HQ) அனுமதி பெற்ற பின்னரே வட்டி, பகுதி அசல் அல்லது கடன் முடிப்பு செய்ய முடியும்.`);
                return false;
              }
            }
          }
        }
      }

      if (bText.includes('Add to Cart') || bText.includes('கூடையில் சேர்')) {
        const modalText = document.body.innerText || '';
        const m = modalText.match(/கடன் எண்:\s*([A-Z0-9\/_-]+)/i);
        if (m && m[1]) {
          const lno = m[1].trim();
          const info = loanRmsDataMap[lno];
          if (info) {
            const st = String(info.stage || '').toUpperCase();
            if ((st === 'AUCTION' || st === 'READY_FOR_AUCTION') && !isValid12HrApproval(info)) {
              ev.preventDefault();
              ev.stopPropagation();
              ev.stopImmediatePropagation();
              alert(`🔒 கடன் (${lno}) '${st}' நிலையில் உள்ளது! RMS-ல் HQ Release Approval பெற்ற பின்னரே கூடையில் சேர்க்க முடியும்.`);
              return false;
            }
            applyHqChargesInsideModal();
          }
        }
      }
    }, true);

    setInterval(() => {
      const ct = document.getElementById('counterTab');
      if (ct && !ct.classList.contains('hidden')) {
        syncActiveCardsSteady();
        applyHqChargesInsideModal();
      }
    }, 2000);
  })();

// ===== Extracted from index.html (Lines 20366 - 20405) =====
  (function initOtpExemptionAutoRetry() {
    if (window._otpExemptionAutoRetryReady) return;
    window._otpExemptionAutoRetryReady = true;

    const origFetch = window.fetch;
    window.fetch = async function(resource, config) {
      const urlStr = typeof resource === 'string' ? resource : (resource?.url || '');
      const isExemptCall = urlStr.includes('/api/otp/request-exemption') || urlStr.includes('/api/hq/approve-otp-exemption');

      if (!isExemptCall) {
        return origFetch.apply(this, arguments);
      }

      let lastResp = null;
      for (let attempt = 0; attempt < 3; attempt++) {
        try {
          const resp = await origFetch.apply(this, arguments);
          lastResp = resp;
          if (resp.ok) return resp;

          const cloneText = await resp.clone().text().catch(() => '');
          const low = cloneText.toLowerCase();
          if ((low.includes('errno 11') || low.includes('temporarily unavailable') || resp.status >= 500) && attempt < 2) {
            await new Promise(r => setTimeout(r, 500 * (attempt + 1)));
            continue;
          }
          return resp;
        } catch (netErr) {
          if (attempt < 2) {
            await new Promise(r => setTimeout(r, 500 * (attempt + 1)));
            continue;
          }
          throw netErr;
        }
      }
      return lastResp;
    };
  })();

// ===== Extracted from index.html (Lines 20408 - 20464) =====
  (function initResilientFetchAndLoaderFix() {
    if (window._resilientFetchAndLoaderFixReady) return;
    window._resilientFetchAndLoaderFixReady = true;

    function forceHideGlobalLoader() {
      const ov = document.getElementById('globalLoadingOverlay');
      if (ov) ov.style.display = 'none';
      if (typeof window._userActionLoading !== 'undefined') {
        window._userActionLoading = false;
      }
    }

    // Alert வந்தாலே லோடிங் திரையை உடனடியாக மறைத்தல்
    const origAlert = window.alert.bind(window);
    window.alert = function(msg) {
      forceHideGlobalLoader();
      return origAlert(msg);
    };

    const prevFetch = window.fetch;
    window.fetch = async function(resource, config) {
      const urlStr = typeof resource === 'string' ? resource : (resource?.url || '');
      const method = String(config?.method || 'GET').toUpperCase();
      const shouldRetry = method === 'POST' || method === 'PUT' || method === 'PATCH' || urlStr.includes('/api/rms/');

      if (!shouldRetry) {
        return prevFetch.apply(this, arguments);
      }

      let lastResp = null;
      for (let attempt = 0; attempt < 3; attempt++) {
        try {
          const resp = await prevFetch.apply(this, arguments);
          lastResp = resp;
          if (resp.ok) return resp;

          const txt = await resp.clone().text().catch(() => '');
          const low = txt.toLowerCase();
          if ((low.includes('errno 11') || low.includes('temporarily unavailable') || resp.status >= 502) && attempt < 2) {
            await new Promise(r => setTimeout(r, 600 * (attempt + 1)));
            continue;
          }
          return resp;
        } catch (err) {
          if (attempt < 2) {
            await new Promise(r => setTimeout(r, 600 * (attempt + 1)));
            continue;
          }
          forceHideGlobalLoader();
          throw err;
        }
      }
      return lastResp;
    };
  })();

// ===== Extracted from index.html (Lines 20466 - 20640) =====
  (function initDeviceSecurityLockV3() {
    if (window._deviceSecurityLockV3Ready) return;
    window._deviceSecurityLockV3Ready = true;

    const baseFetch = window.fetch.bind(window);

    function getOrCreateBrowserDeviceToken() {
      let token = localStorage.getItem('muthusise_trusted_device_id');
      if (!token || !token.startsWith('MSG-PC-')) {
        const rand = (window.crypto && crypto.randomUUID)
          ? crypto.randomUUID()
          : ('DEV-' + Date.now() + '-' + Math.random().toString(36).slice(2, 10));
        token = 'MSG-PC-' + rand.toUpperCase();
        localStorage.setItem('muthusise_trusted_device_id', token);
      }
      return token;
    }

    const myDeviceToken = getOrCreateBrowserDeviceToken();

    function attachDevicePayload(bodyStr) {
      if (!bodyStr) return bodyStr;
      try {
        const obj = typeof bodyStr === 'string' ? JSON.parse(bodyStr) : bodyStr;
        if (obj && typeof obj === 'object') {
          obj.device_token = obj.device_token || myDeviceToken;
          obj.user_agent = obj.user_agent || (navigator.userAgent || '');
          return JSON.stringify(obj);
        }
      } catch (e) {}
      return bodyStr;
    }

    window.fetch = async function(resource, config = {}) {
      const urlStr = typeof resource === 'string' ? resource : (resource?.url || '');
      if (urlStr.includes('/api/auth/staff-login') && config && config.body) {
        config = { ...config, body: attachDevicePayload(config.body) };
      }
      return baseFetch(resource, config);
    };

    const origXhrOpen = XMLHttpRequest.prototype.open;
    const origXhrSend = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.open = function(method, url) {
      this._reqUrl = String(url || '');
      return origXhrOpen.apply(this, arguments);
    };
    XMLHttpRequest.prototype.send = function(body) {
      if (this._reqUrl && this._reqUrl.includes('/api/auth/staff-login') && body) {
        body = attachDevicePayload(body);
      }
      return origXhrSend.call(this, body);
    };

    function injectAdminDeviceManagerBox() {
      const adminTab = document.getElementById('adminPanelTab');
      if (!adminTab || document.getElementById('adminApprovedDevicesSection')) return;

      const box = document.createElement('div');
      box.id = 'adminApprovedDevicesSection';
      box.className = 'bg-white p-5 rounded-2xl shadow-sm border-2 border-rose-300 space-y-3 mt-4';
      box.innerHTML = `
        <div class="flex flex-wrap justify-between items-center gap-2 border-b border-rose-100 pb-2">
          <div>
            <h3 class="text-sm font-extrabold text-brand-violet">💻 அங்கீகரிக்கப்பட்ட கணினிகள் கட்டுப்பாடு (Authorized Systems / Device Lock)</h3>
            <p class="text-[11px] text-slate-600">இங்கே <b>APPROVED</b> நிலையில் உள்ள கம்ப்யூட்டர்களில் மட்டுமே கிளைப் பணியாளர்கள் உள்நுழைய முடியும்</p>
          </div>
          <button type="button" onclick="window.loadAdminDevicesList()" class="px-3 py-1 bg-rose-100 hover:bg-rose-200 text-rose-900 rounded-xl text-xs font-black cursor-pointer">🔄 Refresh</button>
        </div>
        <div class="overflow-x-auto border border-rose-200 rounded-xl">
          <table class="w-full text-xs text-left">
            <thead class="bg-rose-50 text-rose-950 border-b border-rose-200">
              <tr>
                <th class="p-2.5 font-bold">கணினி பெயர் (Label)</th>
                <th class="p-2.5 font-bold">கிளை</th>
                <th class="p-2.5 font-bold">முயன்ற பணியாளர்</th>
                <th class="p-2.5 font-bold">Device ID</th>
                <th class="p-2.5 font-bold">நிலை</th>
                <th class="p-2.5 text-center font-bold">செயல்</th>
              </tr>
            </thead>
            <tbody id="adminDevicesTbody" class="divide-y divide-rose-100 text-slate-700">
              <tr><td colspan="6" class="p-4 text-center text-slate-400">ஏற்றப்படுகிறது...</td></tr>
            </tbody>
          </table>
        </div>
      `;
      adminTab.prepend(box);
      window.loadAdminDevicesList();
    }

    window.loadAdminDevicesList = async function() {
      const tbody = document.getElementById('adminDevicesTbody');
      if (!tbody) return;
      try {
        const res = await baseFetch('/api/admin/devices?t=' + Date.now());
        const out = await res.json();
        const rows = out.data || [];
        window._adminDeviceRows = rows;
        if (!rows.length) {
          tbody.innerHTML = `<tr><td colspan="6" class="p-4 text-center text-slate-400 font-bold">இன்னும் எந்தக் கணினியும் பதிவு செய்யப்படவில்லை</td></tr>`;
          return;
        }
        tbody.innerHTML = rows.map(d => {
          const st = String(d.status || 'PENDING').toUpperCase();
          const badge = st === 'APPROVED'
            ? `<span class="px-2 py-0.5 bg-emerald-100 text-emerald-900 rounded font-black text-[10px]">✅ APPROVED</span>`
            : (st === 'PENDING'
              ? `<span class="px-2 py-0.5 bg-amber-100 text-amber-950 rounded font-black text-[10px]">⏳ PENDING</span>`
              : `<span class="px-2 py-0.5 bg-rose-100 text-rose-900 rounded font-black text-[10px]">🚫 BLOCKED</span>`);

          return `
            <tr data-dev-row-id="${d.id}">
              <td class="p-2.5 font-bold text-slate-900 dev-label-cell">${d.device_label || '-'}</td>
              <td class="p-2.5 font-bold text-brand-violet">${d.branch_name || '-'}</td>
              <td class="p-2.5">${d.requested_by_name || '-'} (${d.requested_by_username || '-'})</td>
              <td class="p-2.5 font-mono text-[10.5px] text-slate-600">${(d.device_token || '').slice(0, 18)}...</td>
              <td class="p-2.5 dev-status-cell">${badge}</td>
              <td class="p-2.5 text-center space-x-1 whitespace-nowrap">
                ${st !== 'APPROVED' ? `<button type="button" onclick="window.handleAdminDeviceAction(${d.id}, 'APPROVE')" style="background-color:#059669;color:#fff;" class="px-2.5 py-1 rounded-lg font-bold text-[11px] cursor-pointer">✓ Approve</button>` : ''}
                ${st === 'APPROVED' ? `<button type="button" onclick="window.handleAdminDeviceAction(${d.id}, 'BLOCK')" style="background-color:#d97706;color:#fff;" class="px-2.5 py-1 rounded-lg font-bold text-[11px] cursor-pointer">🚫 Block</button>` : ''}
                <button type="button" onclick="window.handleAdminDeviceAction(${d.id}, 'DELETE')" class="px-2.5 py-1 bg-rose-100 text-rose-800 rounded-lg font-bold text-[11px] cursor-pointer">Remove</button>
              </td>
            </tr>
          `;
        }).join('');
      } catch (e) {
        console.error("Load devices error:", e);
      }
    };

    window.handleAdminDeviceAction = async function(deviceId, action) {
      const existing = (window._adminDeviceRows || []).find(x => Number(x.id) === Number(deviceId)) || {};
      let newLabel = existing.device_label || '';

      if (action === 'APPROVE') {
        const lbl = prompt("இந்தக் கணினிக்கு அடையாளப் பெயர் கொடுக்கவும் (எ.கா: நாகர்கோவில் கவுண்டர் PC-1):", newLabel || "Branch PC");
        if (lbl === null) return;
        newLabel = (lbl.trim() || newLabel || "Branch PC");
      } else if (!confirm("உறுதி செய்கிறீர்களா?")) {
        return;
      }

      try {
        const u = window.currentUser || JSON.parse(localStorage.getItem('gold_app_user') || '{}');
        const res = await baseFetch(`/api/admin/device/${deviceId}/action`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            action: action,
            device_label: newLabel,
            admin_id: u.id || 1
          })
        });
        const out = await res.json();
        if (!res.ok) {
          return alert("❌ பிழை: " + (out.detail || out.message || "அனுமதி அளிக்க முடியவில்லை"));
        }
        alert(out.message || "✅ நிறைவேற்றப்பட்டது!");
        await window.loadAdminDevicesList();
      } catch (err) {
        alert("❌ சர்வர் தொடர்புப் பிழை: " + err.message);
      }
    };

    const obs = new MutationObserver(() => {
      if (document.getElementById('adminPanelTab') && !document.getElementById('adminApprovedDevicesSection')) {
        injectAdminDeviceManagerBox();
      }
    });
    obs.observe(document.body, { childList: true, subtree: true });
    setTimeout(injectAdminDeviceManagerBox, 700);
  })();

// ===== Extracted from index.html (Lines 20642 - 20830) =====
  (function initLightweightRmsBridge() {
    if (window._lightweightRmsBridgeReady) return;
    window._lightweightRmsBridgeReady = true;

    const RMS_10_KEYS = [
      'can_rms_set_auction_date', 'can_rms_purity_risk', 'can_rms_call_confirm',
      'can_rms_rpad_entry', 'can_rms_hold_request', 'can_rms_hold_approve',
      'can_rms_auction_mark', 'can_rms_release_request', 'can_rms_release_approve',
      'can_rms_print_notice'
    ];
    const KEY_TO_EL = {
      can_rms_set_auction_date: 'perm_rms_set_auction_date',
      can_rms_purity_risk: 'perm_rms_purity_risk',
      can_rms_call_confirm: 'perm_rms_call_confirm',
      can_rms_rpad_entry: 'perm_rms_rpad_entry',
      can_rms_hold_request: 'perm_rms_hold_request',
      can_rms_hold_approve: 'perm_rms_hold_approve',
      can_rms_auction_mark: 'perm_rms_auction_mark',
      can_rms_release_request: 'perm_rms_release_request',
      can_rms_release_approve: 'perm_rms_release_approve',
      can_rms_print_notice: 'perm_rms_print_notice'
    };

    function getLoggedStaff() {
      try { return window.currentUser || JSON.parse(localStorage.getItem('gold_app_user') || '{}'); }
      catch (e) { return {}; }
    }

    function hasAnyRmsAccess() {
      const u = getLoggedStaff();
      if (!u || !u.id) return false;
      const role = String(u.role_key || u.role || '').toUpperCase();
      if (['HQ_ADMIN', 'SUPER_ADMIN', 'ADMIN', 'MD', 'CEO'].includes(role)) return true;
      const p = u.permissions || {};
      return RMS_10_KEYS.some(k => p[k] === true || u[k] === true) ||
        Boolean(p.can_rms_admin || p.can_rms_quality || p.can_rms_notice || p.can_rms_branch || u.can_rms_bulk_auction);
    }

    function escapeHtml(s) {
      return String(s || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    // 1. மேல் மெனுவில் '🛡️ RMS' பொத்தான் -> நேரடியாக /rms பக்கம் திறக்கும்
    function ensureRmsLinkButton() {
      const navBox = document.getElementById('navButtonsContainer');
      if (!navBox || navBox.children.length === 0) return;
      let btn = document.getElementById('btn_rmsHubTab');
      if (!hasAnyRmsAccess()) {
        if (btn) btn.remove();
        return;
      }
      if (!btn) {
        btn = document.createElement('button');
        btn.type = 'button';
        btn.id = 'btn_rmsHubTab';
        btn.innerHTML = '🛡️ RMS';
        btn.className = 'px-3.5 py-1.5 text-xs font-bold rounded-xl bg-purple-900 bg-opacity-40 text-purple-100 hover:bg-opacity-60 border border-purple-400 cursor-pointer';
        btn.onclick = () => {
          if (typeof currentUser !== 'undefined' && currentUser) {
            localStorage.setItem('gold_app_user', JSON.stringify(currentUser));
          }
          window.location.href = '/rms?t=' + Date.now();
        };
        navBox.appendChild(btn);
      }
    }

    // 2. Admin Staff Edit/Save-ல் 10 RMS அனுமதிகள் தொடர்ந்து வேலை செய்ய
    const origEditStaff = window.editStaff;
    if (typeof origEditStaff === 'function') {
      window.editStaff = function(id) {
        origEditStaff.apply(this, arguments);
        const s = (typeof staffCache !== 'undefined' ? staffCache : []).find(x => Number(x.id) === Number(id));
        if (!s) return;
        RMS_10_KEYS.forEach(k => {
          const el = document.getElementById(KEY_TO_EL[k]);
          if (el) el.checked = Boolean(s[k]);
        });
      };
    }

    const origCancelStaff = window.cancelStaffEdit;
    if (typeof origCancelStaff === 'function') {
      window.cancelStaffEdit = function() {
        origCancelStaff.apply(this, arguments);
        RMS_10_KEYS.forEach(k => {
          const el = document.getElementById(KEY_TO_EL[k]);
          if (el) el.checked = false;
        });
      };
    }

    const origFetch = window.fetch.bind(window);
    window.fetch = async function(resource, config = {}) {
      const urlStr = typeof resource === 'string' ? resource : (resource?.url || '');
      if ((urlStr.includes('/api/admin/staff/create') || urlStr.match(/\/api\/admin\/staff\/\d+$/)) && config?.body) {
        try {
          const bodyObj = JSON.parse(config.body);
          RMS_10_KEYS.forEach(k => {
            const el = document.getElementById(KEY_TO_EL[k]);
            if (el) bodyObj[k] = Boolean(el.checked);
          });
          bodyObj.can_rms_admin = Boolean(bodyObj.can_rms_set_auction_date || bodyObj.can_rms_hold_approve || bodyObj.can_rms_release_approve);
          bodyObj.can_rms_quality = Boolean(bodyObj.can_rms_purity_risk);
          bodyObj.can_rms_notice = Boolean(bodyObj.can_rms_call_confirm || bodyObj.can_rms_rpad_entry || bodyObj.can_rms_hold_request || bodyObj.can_rms_auction_mark || bodyObj.can_rms_print_notice);
          bodyObj.can_rms_branch = Boolean(bodyObj.can_rms_release_request);
          config = { ...config, body: JSON.stringify(bodyObj) };
        } catch (e) {}
      }
      return origFetch(resource, config);
    };

    // 3. Admin-ல் RMS Bulk Auction பயனர் அனுமதிப் பெட்டி
    function injectAdminBulkAuctionPermBox() {
      const adminTab = document.getElementById('adminPanelTab');
      if (!adminTab || document.getElementById('adminRmsBulkAuctionPermBox')) return;
      const box = document.createElement('div');
      box.id = 'adminRmsBulkAuctionPermBox';
      box.className = 'bg-white p-5 rounded-2xl shadow-sm border-2 border-purple-300 space-y-3 mt-4';
      box.innerHTML = `
        <div class="flex flex-wrap justify-between items-center gap-2 border-b border-purple-100 pb-2">
          <div>
            <h3 class="text-sm font-extrabold text-purple-900">🔥 RMS மொத்த ஏல நடவடிக்கை &amp; A4 பிரிண்ட் பயனர் அனுமதி</h3>
            <p class="text-[11px] text-slate-600">இங்கே அனுமதி வழங்கப்பட்ட பயனர்கள் மற்றும் HQ Admin-க்கு மட்டுமே /rms-ல் மொத்த ஏல நடவடிக்கை &amp; A4 பிரிண்ட் தெரியும்.</p>
          </div>
          <button type="button" onclick="window.loadRmsBulkAuctionPermList()" class="px-3 py-1 bg-purple-100 hover:bg-purple-200 text-purple-900 rounded-xl text-xs font-black cursor-pointer">🔄 புதுப்பி</button>
        </div>
        <div class="overflow-x-auto max-h-72 border border-purple-200 rounded-xl">
          <table class="w-full text-xs text-left">
            <thead class="bg-purple-50 text-purple-950 border-b border-purple-200 sticky top-0">
              <tr>
                <th class="p-2.5 font-bold">பணியாளர் பெயர்</th>
                <th class="p-2.5 font-bold">பயனர் ID</th>
                <th class="p-2.5 font-bold">பதவி</th>
                <th class="p-2.5 font-bold">கிளை</th>
                <th class="p-2.5 text-center font-bold">RMS Bulk Auction &amp; A4 Print அனுமதி</th>
              </tr>
            </thead>
            <tbody id="adminRmsBulkAuctionPermTbody" class="divide-y divide-purple-100 text-slate-700">
              <tr><td colspan="5" class="p-4 text-center text-slate-400">ஏற்றப்படுகிறது...</td></tr>
            </tbody>
          </table>
        </div>
      `;
      adminTab.prepend(box);
      window.loadRmsBulkAuctionPermList();
    }

    window.loadRmsBulkAuctionPermList = async function() {
      const tbody = document.getElementById('adminRmsBulkAuctionPermTbody');
      if (!tbody) return;
      try {
        const res = await origFetch('/api/admin/rms-auction-permissions?t=' + Date.now());
        const out = await res.json();
        tbody.innerHTML = (out.data || []).map(st => {
          const isHqAdmin = ['HQ_ADMIN', 'SUPER_ADMIN', 'ADMIN', 'MD', 'CEO'].includes(String(st.role_key || '').toUpperCase());
          const isAllowed = isHqAdmin || !!st.can_rms_bulk_auction;
          return `
            <tr>
              <td class="p-2.5 font-bold text-slate-900">${escapeHtml(st.full_name || '-')}</td>
              <td class="p-2.5 font-mono text-slate-600">${escapeHtml(st.username || '-')}</td>
              <td class="p-2.5 font-bold text-purple-900">${escapeHtml(st.role_key || '-')}</td>
              <td class="p-2.5">${escapeHtml(st.branch_name || '-')}</td>
              <td class="p-2.5 text-center">
                ${isHqAdmin
                  ? `<span class="px-2.5 py-1 bg-purple-100 text-purple-900 rounded-lg font-black text-[11px]">👑 HQ ADMIN</span>`
                  : `<button type="button" onclick="window.toggleStaffRmsBulkAuctionPerm(${st.id}, ${!isAllowed})" style="background:${isAllowed ? '#059669' : '#e2e8f0'};color:${isAllowed ? '#fff' : '#334155'};" class="px-3 py-1 rounded-lg font-black text-[11px] cursor-pointer">${isAllowed ? '✅ அனுமதி உள்ளது' : '🚫 அனுமதி இல்லை'}</button>`}
              </td>
            </tr>
          `;
        }).join('');
      } catch (e) {}
    };

    window.toggleStaffRmsBulkAuctionPerm = async function(staffId, allowFlag) {
      const res = await origFetch(`/api/admin/rms-auction-permissions/${staffId}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ can_rms_bulk_auction: allowFlag })
      });
      const out = await res.json();
      alert(out.message || 'மாற்றப்பட்டது');
      window.loadRmsBulkAuctionPermList();
    };

    setInterval(ensureRmsLinkButton, 900);
    setTimeout(() => { ensureRmsLinkButton(); injectAdminBulkAuctionPermBox(); }, 600);
  })();

// ===== Extracted from index.html (Lines 20832 - 20983) =====
  (function initHq15LiveMonitor() {
    if (window._hq15LiveMonitorReady) return;
    window._hq15LiveMonitorReady = true;

    const nativeFetch = window.fetch.bind(window);

    // 1. Browser பழைய தரவை Cache செய்யாமல் எப்போதும் புதிய தரவை எடுத்தல்
    window.fetch = async function(resource, config = {}) {
      let urlStr = typeof resource === "string" ? resource : (resource?.url || "");
      const method = String(config?.method || "GET").toUpperCase();
      if (urlStr.includes("/api/") && method === "GET") {
        const sep = urlStr.includes("?") ? "&" : "?";
        const freshUrl = `${urlStr}${sep}_nc=${Date.now()}`;
        config = {
          ...config,
          cache: "no-store",
          headers: { ...(config.headers || {}), "Cache-Control": "no-cache", "Pragma": "no-cache" }
        };
        if (typeof resource === "string") resource = freshUrl;
      }
      return nativeFetch(resource, config);
    };

    function getLoggedUser() {
      try {
        return window.currentUser || JSON.parse(localStorage.getItem("gold_app_user") || "{}");
      } catch (e) {
        return {};
      }
    }

    function isHqApprover() {
      const u = getLoggedUser();
      if (!u || !u.id) return false;
      const r = String(u.role_key || u.role || "").toUpperCase();
      const p = u.permissions || u;
      return (
        ["HQ_ADMIN", "SUPER_ADMIN", "ADMIN", "MD", "CEO", "AUDITOR"].includes(r) ||
        p.can_approve_loan_deviation || p.can_approve_rebate ||
        p.can_approve_otp_exempt || p.can_approve_packet_otp_exempt ||
        p.can_approve_kyc || p.can_approve_updates ||
        p.can_approve_expenses || p.can_manage_treasury ||
        p.can_manage_gp_stock || p.can_approve_gss_benefit ||
        p.can_approve_si || p.can_rms_admin
      );
    }

    function playNotificationBeep() {
      try {
        const ctx = new (window.AudioContext || window.webkitAudioContext)();
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.setValueAtTime(880, ctx.currentTime);
        gain.gain.setValueAtTime(0.08, ctx.currentTime);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start();
        osc.stop(ctx.currentTime + 0.18);
      } catch (e) {}
    }

    function createFloatingHqWidget() {
      if (!isHqApprover() || document.getElementById("hqLive15Box")) return;

      const box = document.createElement("div");
      box.id = "hqLive15Box";
      box.style.cssText = "position:fixed;bottom:14px;right:14px;z-index:9999;max-width:360px;font-family:sans-serif;";
      box.innerHTML = `
        <div id="hqLive15Drawer" style="display:none;background:#fff;border:2px solid #723a91;border-radius:14px;padding:12px;margin-bottom:8px;box-shadow:0 10px 28px rgba(0,0,0,0.25);font-size:12px;">
          <div style="font-weight:900;color:#4c1d95;border-bottom:1px solid #e9d5ff;padding-bottom:6px;margin-bottom:8px;display:flex;justify-content:space-between;align-items:center;">
            <span>📋 நிலுவையில் உள்ள 15 வகை HQ ஒப்புதல்கள்</span>
            <button type="button" onclick="document.getElementById('hqLive15Drawer').style.display='none'" style="border:none;background:none;font-weight:900;cursor:pointer;font-size:14px;">✖</button>
          </div>
          <div id="hqLive15Rows" style="max-height:260px;overflow-y:auto;line-height:1.7;color:#1e293b;"></div>
        </div>
        <div style="background:linear-gradient(135deg,#723a91,#4c1d95);color:#fff;padding:8px 14px;border-radius:999px;border:2px solid #d4af37;box-shadow:0 4px 16px rgba(0,0,0,0.3);display:flex;align-items:center;gap:10px;font-size:12px;font-weight:800;">
          <span style="width:9px;height:9px;border-radius:50%;background:#34d399;display:inline-block;"></span>
          <span id="hqLive15CountText" onclick="const d=document.getElementById('hqLive15Drawer');d.style.display=d.style.display==='none'?'block':'none';" style="cursor:pointer;">
            🔔 HQ ஒப்புதல்கள்: இணைக்கப்படுகிறது...
          </span>
          <button type="button" onclick="window.refreshAllHqScreensNow()" style="background:#d4af37;color:#1e1b4b;border:none;padding:3px 10px;border-radius:999px;font-weight:900;font-size:11px;cursor:pointer;">
            ⚡ புதுப்பி
          </button>
        </div>
      `;
      document.body.appendChild(box);
    }

    // Logout செய்யாமலேயே திரையில் உள்ள அனைத்து ஒப்புதல் பட்டியல்களையும் உடனே புதுப்பித்தல்
    window.refreshAllHqScreensNow = function() {
      Object.keys(window).forEach(fnName => {
        if (
          typeof window[fnName] === "function" &&
          /^(load|fetch|refresh|get).*(Approval|Pending|Kyc|Deviation|Rebate|Otp|Expense|Treasury|Stock|Benefit|Si|Rd|Gss|Rms|Queue)/i.test(fnName)
        ) {
          try { window[fnName](); } catch (e) {}
        }
      });

      document.querySelectorAll("button").forEach(btn => {
        const t = (btn.innerText || "").trim();
        if (btn.offsetParent !== null && (t.includes("புதுப்பி") || t.includes("Refresh"))) {
          try { btn.click(); } catch (e) {}
        }
      });
    };

    let lastTotal = null;

    async function checkHq15Queues() {
      if (!isHqApprover() || document.hidden) return;
      createFloatingHqWidget();

      try {
        const res = await nativeFetch(`/api/hq/live-pending-pulse?_nc=${Date.now()}`, { cache: "no-store" });
        if (!res.ok) return;
        const data = await res.json();
        const total = Number(data.total_pending || 0);
        const active = data.active_queues || {};

        const countEl = document.getElementById("hqLive15CountText");
        if (countEl) {
          countEl.innerText = `🔔 நிலுவை ஒப்புதல்கள்: ${total} (${data.server_time || ""})`;
        }

        const rowsEl = document.getElementById("hqLive15Rows");
        if (rowsEl) {
          const keys = Object.keys(active);
          rowsEl.innerHTML = keys.length
            ? keys.map(k => `<div style="display:flex;justify-content:space-between;padding:3px 0;border-bottom:1px dashed #e2e8f0;"><span>${k}</span><b style="color:#b91c1c;background:#fef2f2;padding:0 7px;border-radius:6px;">${active[k]}</b></div>`).join("")
            : `<div style="color:#059669;font-weight:700;padding:6px 0;">✅ இப்போது நிலுவை வேண்டுகோள்கள் எதுவும் இல்லை</div>`;
        }

        if (lastTotal !== null && total > lastTotal) {
          playNotificationBeep();
          const drawer = document.getElementById("hqLive15Drawer");
          if (drawer) drawer.style.display = "block";
          window.refreshAllHqScreensNow();
        }
        lastTotal = total;
      } catch (e) {}
    }

    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) checkHq15Queues();
    });
    setInterval(checkHq15Queues, 8000);
    setTimeout(checkHq15Queues, 1500);
  })();

// ===== Extracted from index.html (Lines 20985 - 21074) =====
  (function initOriginalEsmModalLauncher() {
    if (window._originalEsmModalLauncherReady) return;
    window._originalEsmModalLauncherReady = true;

    function getStaffUser() {
      try {
        if (window.currentUser && window.currentUser.id) return window.currentUser;
        for (const k of ["gold_app_user", "currentUser", "user", "staff_user"]) {
          const raw = localStorage.getItem(k);
          if (raw) {
            const parsed = JSON.parse(raw);
            if (parsed && (parsed.id || parsed.role_key)) return parsed;
          }
        }
      } catch (e) {}
      return {};
    }

    function hasEsmAccess() {
      const u = getStaffUser();
      const role = String(u.role_key || u.role || "").toUpperCase();
      const perms = u.permissions || u;
      return (
        ["HQ_ADMIN", "SUPER_ADMIN", "ADMIN", "MD", "CEO"].includes(role) ||
        perms.can_access_hq_packets === true ||
        perms.can_approve_hq_packets === true ||
        perms.can_manage_users === true
      );
    }

    function syncEsmMenuAndHideOldButtons() {
      const allowed = hasEsmAccess();
      const oldVaultBtn = document.getElementById("btnOpenHqPacketHub");

      if (oldVaultBtn) {
        oldVaultBtn.style.setProperty("display", "none", "important");
      }

      if (!allowed) {
        const esmBtn = document.getElementById("topMenuBtnESM");
        if (esmBtn) esmBtn.remove();
        return;
      }

      const navBox = document.getElementById("navButtonsContainer");
      if (!navBox || navBox.children.length === 0) return;

      let esmBtn = document.getElementById("topMenuBtnESM");
      if (!esmBtn) {
        esmBtn = document.createElement("button");
        esmBtn.type = "button";
        esmBtn.id = "topMenuBtnESM";
        esmBtn.className = "px-3.5 py-1.5 text-xs font-black rounded-xl cursor-pointer";
        esmBtn.style.cssText = "background:linear-gradient(135deg,#723a91,#4c1d95);color:#fde047;border:1.5px solid #d4af37;font-weight:900;cursor:pointer;";
        esmBtn.innerHTML = "🔐 ESM";
        navBox.appendChild(esmBtn);
      }

      esmBtn.onclick = function(e) {
        e.preventDefault();
        e.stopPropagation();
        if (!hasEsmAccess()) {
          return alert("⛔ உங்களுக்கு External Storage Management (ESM) அனுமதி இல்லை!");
        }
        const u = getStaffUser();
        if (u && (u.id || u.username)) {
          const serialized = JSON.stringify(u);
          try { localStorage.setItem("gold_app_user", serialized); } catch (err) {}
          try { sessionStorage.setItem("gold_app_user", serialized); } catch (err) {}
          try { window.name = "MSG_RMS_USER:" + serialized; } catch (err) {}
        }
        window.location.href = "/esm?t=" + Date.now();
      };
    }

    let _esmObsTimer = null;
    const obs = new MutationObserver(() => {
      if (_esmObsTimer) return;
      _esmObsTimer = setTimeout(() => {
        _esmObsTimer = null;
        syncEsmMenuAndHideOldButtons();
      }, 450);
    });
    if (document.body) obs.observe(document.body, { childList: true, subtree: true });

    setTimeout(syncEsmMenuAndHideOldButtons, 500);
    setTimeout(syncEsmMenuAndHideOldButtons, 1500);
  })();

// ===== Extracted from index.html (Lines 21076 - 21321) =====
  (function initMisSplitPermissionEngineV2() {
    if (window._misSplitPermV2Ready) return;
    window._misSplitPermV2Ready = true;

    let cachedStaffRows = [];

    function getLoggedInUser() {
      try {
        if (window.currentUser && window.currentUser.id) return window.currentUser;
        for (const k of ["gold_app_user", "currentUser", "user", "staff_user", "mg_user"]) {
          const raw = localStorage.getItem(k);
          if (raw) {
            const parsed = JSON.parse(raw);
            if (parsed && (parsed.id || parsed.role_key || parsed.username)) return parsed;
          }
        }
      } catch (e) {}
      return {};
    }

    function getMisAccessFlags() {
      const u = getLoggedInUser();
      const role = String(u.role_key || u.role || "").toUpperCase();
      const perms = u.permissions || u;

      const headerTxt = (document.body.innerText || "").slice(0, 700).toUpperCase();
      const isAdmin =
        ["HQ_ADMIN", "SUPER_ADMIN", "ADMIN", "MD", "CEO"].includes(role) ||
        perms.can_manage_users === true ||
        headerTxt.includes("ROLE: HQ ADMIN") ||
        headerTxt.includes("ROLE: ADMIN");

      const canReminder = isAdmin || perms.can_access_mis === true || String(perms.can_access_mis) === "true";
      const canIncentive = isAdmin || perms.can_access_mis_incentive === true || String(perms.can_access_mis_incentive) === "true";

      return {
        isAdmin,
        canReminder,
        canIncentive,
        canAnyMis: canReminder || canIncentive
      };
    }

    // 1. பணியாளர் அனுமதிப் படிவத்தில் 17-வது விருப்பத்தை 17A & 17B என இரண்டாகப் பிரித்தல்
    function splitMisCheckboxInStaffForm() {
      const labels = Array.from(document.querySelectorAll("label"));
      const oldMisLabel = labels.find(lbl => {
        if (lbl.dataset.misSplitDone) return false;
        const txt = (lbl.textContent || "").trim();
        return txt.includes("17. MIS மெனு") || txt.includes("MIS Menu Access");
      });

      if (!oldMisLabel) return;
      const origChk = oldMisLabel.querySelector("input[type='checkbox']");
      if (!origChk) return;

      oldMisLabel.dataset.misSplitDone = "1";

      const firstSpan = oldMisLabel.querySelector("span");
      if (firstSpan) {
        firstSpan.innerHTML = "📊 <b>17A. கிளை நினைவூட்டல் கண்காணிப்பு அணுகல்</b> (MIS - Reminder Monitoring)";
      } else {
        oldMisLabel.innerHTML = "";
        oldMisLabel.appendChild(origChk);
        oldMisLabel.insertAdjacentHTML("beforeend", " <span>📊 <b>17A. கிளை நினைவூட்டல் கண்காணிப்பு அணுகல்</b> (MIS - Reminder Monitoring)</span>");
      }

      let incLabel = document.getElementById("label_can_access_mis_incentive");
      if (!incLabel) {
        incLabel = oldMisLabel.cloneNode(true);
        incLabel.id = "label_can_access_mis_incentive";
        incLabel.dataset.misSplitDone = "1";
        const incChk = incLabel.querySelector("input[type='checkbox']");
        if (incChk) {
          incChk.id = "perm_can_access_mis_incentive";
          incChk.name = "can_access_mis_incentive";
          incChk.checked = false;
        }
        const incSpan = incLabel.querySelector("span");
        if (incSpan) {
          incSpan.innerHTML = "🏆 <b>17B. பணியாளர் வணிக இன்சென்டிவ் & புள்ளி மேலாண்மை</b> (MIS - Incentive & Points)";
        }
        oldMisLabel.insertAdjacentElement("afterend", incLabel);
      }
    }

    // 2. Staff Save / Update API அழைப்புகளில் can_access_mis_incentive மதிப்பை இணைத்தல் & பட்டியலைப் புதுப்பித்தல்
    const origFetch = window.fetch.bind(window);
    window.fetch = async function(resource, config = {}) {
      const urlStr = typeof resource === "string" ? resource : (resource?.url || "");
      const method = String(config?.method || "GET").toUpperCase();

      if ((urlStr.includes("/api/admin/staff/create") || urlStr.match(/\/api\/admin\/staff\/\d+/)) && (method === "POST" || method === "PUT")) {
        try {
          const incChk = document.getElementById("perm_can_access_mis_incentive");
          if (incChk && config.body && typeof config.body === "string") {
            const bodyObj = JSON.parse(config.body);
            bodyObj.can_access_mis_incentive = !!incChk.checked;
            config = { ...config, body: JSON.stringify(bodyObj) };
          }
        } catch (e) {}
      }

      const resp = await origFetch.apply(this, [resource, config]);

      if (urlStr.includes("/api/admin/staff")) {
        resp.clone().json().then(d => {
          if (d && Array.isArray(d.data)) cachedStaffRows = d.data;
        }).catch(() => {});
      }
      return resp;
    };

    // 3. Edit Staff பொத்தானை அழுத்தும்போது அந்தப் பணியாளரின் 17B மதிப்பைத் துல்லியமாக Checkbox-ல் ஏற்றுதல்
    document.addEventListener("click", async function(e) {
      const btn = e.target.closest("button");
      if (!btn) return;
      const txt = (btn.innerText || "").trim();
      if (txt.includes("Edit") || txt.includes("திருத்து")) {
        const row = btn.closest("tr");
        const rowTxt = row ? row.innerText : "";

        if (!cachedStaffRows.length) {
          try {
            const r = await origFetch("/api/admin/staff?t=" + Date.now());
            const j = await r.json();
            if (j && Array.isArray(j.data)) cachedStaffRows = j.data;
          } catch (err) {}
        }

        setTimeout(() => {
          splitMisCheckboxInStaffForm();
          const incChk = document.getElementById("perm_can_access_mis_incentive");
          if (incChk && cachedStaffRows.length) {
            const matched = cachedStaffRows.find(s =>
              (s.username && rowTxt.includes(s.username)) ||
              (s.full_name && rowTxt.includes(s.full_name))
            );
            if (matched) {
              incChk.checked = matched.can_access_mis_incentive === true;
            }
          }
        }, 150);
      }
    }, true);

    // 4. MIS மேல் பட்டன் & MIS பக்கத்திற்குள் உள்ள 2 கார்டுகள் + கீழ் அட்டவணைப் பெட்டிகளைக் கட்டுப்படுத்துதல்
    let autoOpenedIncentiveModal = false;

    function enforceMisMenuAndCards() {
      const flags = getMisAccessFlags();

      // மேல் பட்டையில் உள்ள MIS பொத்தானைக் கட்டுப்படுத்துதல்
      const allBtns = Array.from(document.querySelectorAll("button"));
      const misTopBtn = allBtns.find(b => {
        const t = (b.innerText || "").trim();
        return t === "MIS" || t.endsWith(" MIS");
      });

      if (misTopBtn) {
        if (flags.canAnyMis) {
          misTopBtn.style.removeProperty("display");
        } else {
          misTopBtn.style.setProperty("display", "none", "important");
        }
      }

      if (!flags.canAnyMis) return;

      // A. MIS பக்கத்திற்குள் உள்ள 2 கார்டு பொத்தான்களைக் கட்டுப்படுத்துதல்
      let reminderCardBtn = null;
      let incentiveCardBtn = null;

      document.querySelectorAll("button, div.cursor-pointer").forEach(el => {
        const t = (el.innerText || "").trim();
        if (!t || t.length > 140) return;

        if (t.includes("கிளை நினைவூட்டல்") && t.includes("கண்காணிப்பு") && !t.includes("MIS —")) {
          reminderCardBtn = el;
          el.style.setProperty("display", flags.canReminder ? "" : "none", "important");
        }
        if (t.includes("பணியாளர் இன்சென்டிவ்") && t.includes("விதிகள் & அறிக்கை") && !t.includes("MIS —")) {
          incentiveCardBtn = el;
          el.style.setProperty("display", flags.canIncentive ? "" : "none", "important");
        }
      });

      // B. கீழே இயல்புநிலையாகத் திறந்திருக்கும் "கிளை வட்டி & கடன் நினைவூட்டல் கண்காணிப்பு" அட்டவணைப் பெட்டியை முழுமையாக மறைத்தல்
      document.querySelectorAll("div, section, table").forEach(el => {
        const txt = el.innerText || "";
        if (
          txt.includes("மொத்த முடிந்த சதவீதம்") &&
          txt.includes("வரச் சம்மதித்தவர்கள்") &&
          !txt.includes("MIS — மேலாண்மை தகவல்")
        ) {
          // அந்த அட்டவணைப் பெட்டியின் வெளிப்புற Wrapper வரை சென்று மறைத்தல்
          let targetBox = el;
          while (
            targetBox.parentElement &&
            !(targetBox.parentElement.innerText || "").includes("MIS — மேலாண்மை தகவல்") &&
            targetBox.parentElement.tagName !== "BODY"
          ) {
            targetBox = targetBox.parentElement;
          }
          targetBox.style.setProperty("display", flags.canReminder ? "" : "none", "important");
        }
      });

      // C. 17B (இன்சென்டிவ்) மட்டும் அனுமதி உள்ளவருக்கு MIS திறந்தவுடன் தானாகவே இன்சென்டிவ் சாரளத்தைத் திறத்தல்
      const misHeaderVisible = Array.from(document.querySelectorAll("h1, h2, h3, div")).some(
        el => el.offsetParent !== null && (el.textContent || "").includes("MIS — மேலாண்மை தகவல்")
      );

      if (misHeaderVisible && !flags.canReminder && flags.canIncentive && !autoOpenedIncentiveModal) {
        autoOpenedIncentiveModal = true;
        setTimeout(() => {
          if (typeof window.openIncentiveDashboardModal === "function") {
            window.openIncentiveDashboardModal();
          } else if (incentiveCardBtn) {
            incentiveCardBtn.click();
          }
        }, 120);
      }
      if (!misHeaderVisible) {
        autoOpenedIncentiveModal = false;
      }
    }

    let _misObsTimer = null;
    const obs = new MutationObserver(() => {
      if (_misObsTimer) return;
      _misObsTimer = setTimeout(() => {
        _misObsTimer = null;
        splitMisCheckboxInStaffForm();
        enforceMisMenuAndCards();
      }, 400);
    });
    obs.observe(document.body, { childList: true, subtree: true });

    setTimeout(() => {
      splitMisCheckboxInStaffForm();
      enforceMisMenuAndCards();
    }, 500);
  })();

// ===== Extracted from index.html (Lines 21324 - 21849) =====
  (function initWebsiteCmsModule() {
    if (window._websiteCmsReady) return;
    window._websiteCmsReady = true;

    let cachedStaffListCms = [];

    function getLoggedUser() {
      try {
        if (window.currentUser && window.currentUser.id) return window.currentUser;
        for (const k of ["gold_app_user", "currentUser", "user", "staff_user", "mg_user"]) {
          const raw = localStorage.getItem(k);
          if (raw) {
            const p = JSON.parse(raw);
            if (p && (p.id || p.role_key)) return p;
          }
        }
      } catch (e) {}
      return {};
    }

    function canManageWebsite() {
      const u = getLoggedUser();
      const role = String(u.role_key || u.role || "").toUpperCase();
      const perms = u.permissions || u;
      const headerTxt = (document.body.innerText || "").slice(0, 700).toUpperCase();
      const isAdmin =
        ["HQ_ADMIN", "SUPER_ADMIN", "ADMIN", "MD", "CEO"].includes(role) ||
        perms.can_manage_users === true ||
        headerTxt.includes("ROLE: HQ ADMIN") ||
        headerTxt.includes("ROLE: ADMIN");

      return isAdmin || perms.can_access_website_cms === true || String(perms.can_access_website_cms) === "true";
    }

    // 1. Admin -> பணியாளர் அனுமதிப் படிவத்தில் மட்டும் (17B-க்குக் கீழே) Website CMS Checkbox-ஐ இணைத்தல்
    function injectWebsiteCmsPermissionCheckbox() {
      const existing = document.getElementById("label_can_access_website_cms");
      const labels = Array.from(document.querySelectorAll("label"));
      const anchorLabel = labels.find(lbl => {
        if (lbl.id === "label_can_access_website_cms") return false;
        const t = (lbl.textContent || "").trim();
        return t.includes("17B.") || t.includes("17A.") || t.includes("16. Company Bank Passbook");
      });

      if (!anchorLabel) {
        if (existing) existing.remove();
        return;
      }

      // அந்தப் படிவம் hidden கிளாஸ் கொண்ட மறைந்த பிரிவுக்குள் இல்லை என்பதை உறுதி செய்தல்
      const hiddenParent = anchorLabel.closest(".hidden, [style*='display: none'], [style*='display:none']");
      if (hiddenParent) {
        if (existing) existing.remove();
        return;
      }

      if (existing) return;

      const cmsLabel = anchorLabel.cloneNode(true);
      cmsLabel.id = "label_can_access_website_cms";
      cmsLabel.dataset.misSplitDone = "1";

      const chk = cmsLabel.querySelector("input[type='checkbox']");
      if (chk) {
        chk.id = "perm_can_access_website_cms";
        chk.name = "can_access_website_cms";
        chk.checked = false;
      }

      const span = cmsLabel.querySelector("span");
      if (span) {
        span.innerHTML = "🌐 <b>20. Website CMS அணுகல்</b> (தினசரி விலை & நகை அங்காடி படங்கள்)";
      } else {
        cmsLabel.innerHTML = "";
        if (chk) cmsLabel.appendChild(chk);
        cmsLabel.insertAdjacentHTML("beforeend", " <span>🌐 <b>20. Website CMS அணுகல்</b> (தினசரி விலை & நகை அங்காடி படங்கள்)</span>");
      }

      // 17B வரிக்கு நேர் கீழேயே ஒரே வரிசையில் அழகாக இணைத்தல்
      anchorLabel.insertAdjacentElement("afterend", cmsLabel);
    }

    // 2. Staff Create / Update API அழைப்புகளில் can_access_website_cms மதிப்பை இணைத்தல்
    const origFetchCms = window.fetch.bind(window);
    window.fetch = async function(resource, config = {}) {
      const urlStr = typeof resource === "string" ? resource : (resource?.url || "");
      const method = String(config?.method || "GET").toUpperCase();

      if ((urlStr.includes("/api/admin/staff/create") || urlStr.match(/\/api\/admin\/staff\/\d+/)) && (method === "POST" || method === "PUT")) {
        try {
          const cmsChk = document.getElementById("perm_can_access_website_cms");
          if (cmsChk && config.body && typeof config.body === "string") {
            const bodyObj = JSON.parse(config.body);
            bodyObj.can_access_website_cms = !!cmsChk.checked;
            config = { ...config, body: JSON.stringify(bodyObj) };
          }
        } catch (e) {}
      }

      const resp = await origFetchCms.apply(this, [resource, config]);
      if (urlStr.includes("/api/admin/staff")) {
        resp.clone().json().then(d => {
          if (d && Array.isArray(d.data)) cachedStaffListCms = d.data;
        }).catch(() => {});
      }
      return resp;
    };

    // 3. Edit Staff அழுத்தும்போது அந்தப் பணியாளரின் can_access_website_cms மதிப்பை Checkbox-ல் நிரப்புதல்
    document.addEventListener("click", async function(e) {
      const btn = e.target.closest("button");
      if (!btn) return;
      const txt = (btn.innerText || "").trim();
      if (txt.includes("Edit") || txt.includes("திருத்து")) {
        const row = btn.closest("tr");
        const rowTxt = row ? row.innerText : "";

        if (!cachedStaffListCms.length) {
          try {
            const r = await origFetchCms("/api/admin/staff?_t=" + Date.now());
            const j = await r.json();
            if (j && Array.isArray(j.data)) cachedStaffListCms = j.data;
          } catch (err) {}
        }

        setTimeout(() => {
          injectWebsiteCmsPermissionCheckbox();
          const cmsChk = document.getElementById("perm_can_access_website_cms");
          if (cmsChk && cachedStaffListCms.length) {
            const matched = cachedStaffListCms.find(s =>
              (s.username && rowTxt.includes(s.username)) ||
              (s.full_name && rowTxt.includes(s.full_name))
            );
            if (matched) {
              cmsChk.checked = matched.can_access_website_cms === true;
            }
          }
        }, 160);
      }
    }, true);

    // 4. அனுமதி உள்ளவர்களுக்கு மட்டும் மேல் பட்டையில் "🌐 Website CMS" பொத்தானைக் காட்டுதல்
    function injectWebsiteMenuButton() {
      const allowed = canManageWebsite();
      const existingBtn = document.getElementById("topMenuBtnWebCms");
      if (!allowed) {
        if (existingBtn) existingBtn.remove();
        return;
      }
      if (existingBtn) return;

      const allBtns = Array.from(document.querySelectorAll("button"));
      const anchorBtn = allBtns.find(b => {
        const t = (b.innerText || "").trim();
        return b.offsetParent !== null && (t.includes("MIS") || t.includes("CRM") || t.includes("AMS") || t.includes("Counter"));
      });
      if (!anchorBtn || !anchorBtn.parentElement) return;

      const btn = document.createElement("button");
      btn.type = "button";
      btn.id = "topMenuBtnWebCms";
      btn.className = anchorBtn.className;
      btn.style.cssText = "background:linear-gradient(135deg,#723a91,#581c87);color:#fde047;border:1.5px solid #d4af37;font-weight:900;cursor:pointer;";
      btn.innerHTML = "🌐 Website CMS";
      btn.onclick = function(e) {
        e.preventDefault();
        e.stopPropagation();
        window.openWebsiteCmsModal();
      };
      anchorBtn.parentElement.appendChild(btn);
    }

    function ensureWebsiteCmsModal() {
      if (document.getElementById("websiteCmsModal")) return;
      const modal = document.createElement("div");
      modal.id = "websiteCmsModal";
      modal.className = "fixed inset-0 z-50 hidden items-center justify-center bg-black/60 p-2 sm:p-4 overflow-y-auto";
      modal.innerHTML = `
        <div class="bg-white w-full max-w-6xl rounded-2xl shadow-2xl border-2 overflow-hidden my-auto" style="border-color:#d4af37;">
          <div class="p-4 flex flex-wrap justify-between items-center gap-2 text-white" style="background:linear-gradient(135deg,#723a91,#4c1d95);">
            <div>
              <div class="text-base sm:text-lg font-black" style="color:#fde047;">🌐 Muthusise Gold Website CMS (www.muthusisegold.com)</div>
              <div class="text-xs text-purple-100">தினசரி தங்க/வெள்ளி விலை • நகை அங்காடி படங்கள் & கேட்டகிரி • இணையதள விசாரணைகள்</div>
            </div>
            <button type="button" onclick="window.closeWebsiteCmsModal()" class="px-3 py-1 rounded-xl bg-white/20 hover:bg-white/30 font-black text-sm cursor-pointer">✖ மூடு</button>
          </div>

          <div class="p-3 bg-purple-50 border-b border-purple-200 flex flex-wrap gap-2">
            <button type="button" id="webTabRates" onclick="window.switchWebsiteCmsTab('RATES')" class="px-3.5 py-1.5 rounded-xl text-xs font-black bg-purple-900 text-amber-300 cursor-pointer">🪙 தினசரி தங்க/வெள்ளி விலை</button>
            <button type="button" id="webTabItems" onclick="window.switchWebsiteCmsTab('ITEMS')" class="px-3.5 py-1.5 rounded-xl text-xs font-bold bg-white text-purple-900 border border-purple-200 cursor-pointer">💎 நடப்பு நகைகள் (எடிட் / நீக்கு)</button>
            <button type="button" id="webTabAdd" onclick="window.switchWebsiteCmsTab('ADD')" class="px-3.5 py-1.5 rounded-xl text-xs font-bold bg-white text-purple-900 border border-purple-200 cursor-pointer">➕ புதிய நகை சேர்த்தல்</button>
            <button type="button" id="webTabCats" onclick="window.switchWebsiteCmsTab('CATS')" class="px-3.5 py-1.5 rounded-xl text-xs font-bold bg-white text-purple-900 border border-purple-200 cursor-pointer">🏷️ கேட்டகிரி & 🌐 லீட்ஸ்</button>
          </div>

          <div class="p-4 max-h-[78vh] overflow-y-auto space-y-4 text-xs">
            <div id="webSecRates" class="space-y-3">
              <div id="webRatesMeta" class="p-2.5 rounded-xl bg-amber-50 border border-amber-200 text-amber-950 font-bold">தரவுகள் ஏற்றப்படுகின்றன...</div>
              <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div class="p-3 rounded-xl border border-amber-200 bg-amber-50/40 space-y-2">
                  <div class="font-black text-amber-900">🟡 22K தங்கம் (1 கிராம்) ₹</div>
                  <input id="wc_g22_1g" type="number" class="w-full p-2 border rounded-lg font-black text-sm" oninput="document.getElementById('wc_g22_8g').value = (Number(this.value||0)*8)">
                </div>
                <div class="p-3 rounded-xl border border-amber-200 bg-amber-50/40 space-y-2">
                  <div class="font-black text-amber-900">🟡 22K தங்கம் 1 பவுன் (8 கிராம்) ₹</div>
                  <input id="wc_g22_8g" type="number" class="w-full p-2 border rounded-lg font-black text-sm">
                </div>
                <div class="p-3 rounded-xl border border-amber-200 bg-amber-50/40 space-y-2">
                  <div class="font-black text-amber-900">🟡 24K சுத்த தங்கம் (1 கிராம்) ₹</div>
                  <input id="wc_g24_1g" type="number" class="w-full p-2 border rounded-lg font-black text-sm">
                </div>
                <div class="p-3 rounded-xl border border-slate-200 bg-slate-50 space-y-2">
                  <div class="font-black text-slate-800">⚪ வெள்ளி (1 கிராம்) ₹</div>
                  <input id="wc_s_1g" type="number" step="0.5" class="w-full p-2 border rounded-lg font-black text-sm" oninput="document.getElementById('wc_s_1kg').value = Math.round(Number(this.value||0)*1000)">
                </div>
                <div class="p-3 rounded-xl border border-slate-200 bg-slate-50 space-y-2">
                  <div class="font-black text-slate-800">⚪ வெள்ளி (1 கிலோ) ₹</div>
                  <input id="wc_s_1kg" type="number" class="w-full p-2 border rounded-lg font-black text-sm">
                </div>
                <div class="p-3 rounded-xl border border-purple-200 bg-purple-50/50 space-y-2">
                  <div class="font-black text-purple-900">💰 நகைக் கடன் உச்சவரம்பு (/g) ₹</div>
                  <input id="wc_loan_max" type="number" class="w-full p-2 border rounded-lg font-black text-sm">
                </div>
              </div>
              <button type="button" onclick="window.saveWebsiteDailyRates()" class="w-full py-2.5 rounded-xl font-black text-sm text-amber-300 shadow cursor-pointer" style="background:linear-gradient(135deg,#723a91,#4c1d95);">
                🚀 இணையதளத்தில் விலையை உடனே புதுப்பிக்குக
              </button>
            </div>

            <div id="webSecItems" class="hidden space-y-3">
              <div id="webProductsList" class="grid grid-cols-1 md:grid-cols-2 gap-3">ஏற்றப்படுகிறது...</div>
            </div>

            <div id="webSecAdd" class="hidden space-y-3">
              <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div><label class="font-bold">நகை குறியீட்டு எண்*</label><input id="wn_code" placeholder="MGS-001" class="w-full p-2 border rounded-lg mt-1"></div>
                <div><label class="font-bold">நகை பெயர்*</label><input id="wn_title" placeholder="பாரம்பரிய தங்க வளையல்" class="w-full p-2 border rounded-lg mt-1"></div>
                <div><label class="font-bold">கேட்டகிரி*</label><select id="wn_cat" class="w-full p-2 border rounded-lg mt-1"></select></div>
                <div><label class="font-bold">பயன்படுத்துபவர்</label><select id="wn_who" class="w-full p-2 border rounded-lg mt-1"><option>பெண்கள்</option><option>ஆண்கள்</option><option>மணப்பெண்</option><option>குழந்தைகள்</option><option>அனைவருக்கும்</option></select></div>
                <div><label class="font-bold">அளவு (Size)</label><input id="wn_size" placeholder="2.4, 2.6 / 18 Inches" class="w-full p-2 border rounded-lg mt-1"></div>
                <div><label class="font-bold">மொத்த எடை (g)*</label><input id="wn_gross" type="number" step="0.001" value="8.000" class="w-full p-2 border rounded-lg mt-1"></div>
                <div><label class="font-bold">நிகர எடை (g)*</label><input id="wn_net" type="number" step="0.001" value="8.000" class="w-full p-2 border rounded-lg mt-1"></div>
                <div><label class="font-bold">சேதாரம் %</label><input id="wn_waste" type="number" step="0.1" value="7.5" class="w-full p-2 border rounded-lg mt-1"></div>
                <div><label class="font-bold">செய்கூலி %</label><input id="wn_make" type="number" step="0.1" value="2.5" class="w-full p-2 border rounded-lg mt-1"></div>
                <div><label class="font-bold">இதர செலவு ₹</label><input id="wn_other" type="number" value="45" class="w-full p-2 border rounded-lg mt-1"></div>
                <div class="sm:col-span-2"><label class="font-bold">நகைப் புகைப்படங்கள் (1-4 படங்கள்)*</label><input id="wn_files" type="file" multiple accept="image/*" class="w-full p-1.5 border rounded-lg mt-1 bg-purple-50"></div>
              </div>
              <div><label class="font-bold">விளக்கம்</label><textarea id="wn_desc" rows="2" placeholder="சிறப்பம்சங்கள்..." class="w-full p-2 border rounded-lg mt-1"></textarea></div>
              <button type="button" onclick="window.createNewWebsiteProduct()" style="background-color:#4c1d95 !important; color:#fde047 !important; border:2px solid #d4af37 !important; width:100%; padding:10px 16px; border-radius:12px; font-weight:900; font-size:13px; cursor:pointer; box-shadow:0 4px 12px rgba(76,29,149,0.3);">
                💎 புதிய நகையை இணையதளத்தில் வெளியிடுக
              </button>
            </div>

            <div id="webSecCats" class="hidden space-y-4">
              <div class="p-3 rounded-xl border border-purple-200 bg-purple-50/40 space-y-2">
                <div class="font-black text-purple-950">🏷️ புதிய கேட்டகிரி சேர்த்தல்</div>
                <div class="flex flex-wrap gap-2">
                  <input id="wc_new_cat_ta" placeholder="தமிழ் பெயர் (எ.கா: ஒட்டியாணம்)" class="p-2 border rounded-lg flex-1">
                  <input id="wc_new_cat_slug" placeholder="Slug (எ.கா: oddiyanam)" class="p-2 border rounded-lg flex-1">
                  <button type="button" onclick="window.addWebsiteCategory()" class="px-4 py-2 rounded-lg bg-purple-900 text-amber-300 font-black cursor-pointer">➕ உருவாக்கு</button>
                </div>
                <div id="wc_cat_badges" class="flex flex-wrap gap-2 pt-2"></div>
              </div>

              <div class="space-y-2">
                <div class="font-black text-purple-950">🌐 இணையதள விசாரணைகள் (Website Leads)</div>
                <div class="overflow-x-auto max-h-64 border rounded-xl">
                  <table class="w-full text-left text-xs">
                    <thead class="bg-purple-900 text-amber-300">
                      <tr><th class="p-2">தேதி</th><th class="p-2">வகை</th><th class="p-2">பெயர்</th><th class="p-2">மொபைல்</th><th class="p-2">இடம்</th><th class="p-2">விபரம்</th></tr>
                    </thead>
                    <tbody id="wc_leads_tbody" class="divide-y"></tbody>
                  </table>
                </div>
              </div>
            </div>
          </div>
        </div>
      `;
      document.body.appendChild(modal);
    }

    let webCategoriesCache = [];
    let webProductsCache = [];

    window.openWebsiteCmsModal = function() {
      if (!canManageWebsite()) return alert("⛔ உங்களுக்கு Website CMS அணுகல் இல்லை!");
      ensureWebsiteCmsModal();
      const m = document.getElementById("websiteCmsModal");
      m.classList.remove("hidden");
      m.style.display = "flex";
      window.switchWebsiteCmsTab("RATES");
    };

    window.closeWebsiteCmsModal = function() {
      const m = document.getElementById("websiteCmsModal");
      if (m) { m.classList.add("hidden"); m.style.display = "none"; }
    };

    window.switchWebsiteCmsTab = async function(tab) {
      ["Rates", "Items", "Add", "Cats"].forEach(k => {
        const sec = document.getElementById("webSec" + k);
        const btn = document.getElementById("webTab" + k);
        const active = k.toUpperCase() === tab;
        if (sec) sec.classList.toggle("hidden", !active);
        if (btn) btn.className = active
          ? "px-3.5 py-1.5 rounded-xl text-xs font-black bg-purple-900 text-amber-300 cursor-pointer"
          : "px-3.5 py-1.5 rounded-xl text-xs font-bold bg-white text-purple-900 border border-purple-200 cursor-pointer";
      });

      if (tab === "RATES") await loadWebRates();
      if (tab === "ITEMS") { await loadWebCategories(); await loadWebProducts(); }
      if (tab === "ADD") await loadWebCategories();
      if (tab === "CATS") { await loadWebCategories(); await loadWebLeads(); }
    };

    async function loadWebRates() {
      const res = await fetch("/api/website/daily-rates?_t=" + Date.now());
      const out = await res.json();
      const d = out.data || {};
      document.getElementById("wc_g22_1g").value = d.gold_22k_1g ?? 7150;
      document.getElementById("wc_g22_8g").value = d.gold_22k_8g ?? 57200;
      document.getElementById("wc_g24_1g").value = d.gold_24k_1g ?? 7790;
      document.getElementById("wc_s_1g").value = d.silver_1g ?? 99;
      document.getElementById("wc_s_1kg").value = d.silver_1kg ?? 99000;
      document.getElementById("wc_loan_max").value = d.jewel_loan_max ?? 5600;
      const upd = d.updated_at ? String(d.updated_at).slice(0, 19).replace("T", " ") : "-";
      document.getElementById("webRatesMeta").innerText = `🕒 கடைசி அப்டேட்: ${upd} | பதிவு செய்தவர்: ${d.updated_by || "நிர்வாகம்"}`;
    }

    window.saveWebsiteDailyRates = async function() {
      const u = getLoggedUser();
      const payload = {
        gold_22k_1g: Number(document.getElementById("wc_g22_1g").value),
        gold_22k_8g: Number(document.getElementById("wc_g22_8g").value),
        gold_24k_1g: Number(document.getElementById("wc_g24_1g").value),
        silver_1g: Number(document.getElementById("wc_s_1g").value),
        silver_1kg: Number(document.getElementById("wc_s_1kg").value),
        jewel_loan_max: Number(document.getElementById("wc_loan_max").value),
        updated_by: u.full_name || u.username || "Authorized Staff"
      };
      const res = await fetch("/api/website/daily-rates", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload)
      });
      const out = await res.json();
      alert(res.ok ? "🎉 " + out.message : "❌ " + out.detail);
      if (res.ok) loadWebRates();
    };

    async function loadWebCategories() {
      const res = await fetch("/api/website/categories?_t=" + Date.now());
      const out = await res.json();
      webCategoriesCache = out.data || [];

      const addSel = document.getElementById("wn_cat");
      if (addSel) {
        addSel.innerHTML = webCategoriesCache.map(c => `<option value="${c.slug}">${c.name_ta}</option>`).join("") || `<option value="general">General</option>`;
      }
      const badgeBox = document.getElementById("wc_cat_badges");
      if (badgeBox) {
        badgeBox.innerHTML = webCategoriesCache.map(c => `
          <span class="px-2.5 py-1 rounded-lg bg-white border border-purple-200 font-bold flex items-center gap-2">
            🏷️ ${c.name_ta} (${c.slug})
            <button type="button" onclick="window.deleteWebsiteCategory(${c.id})" class="text-rose-600 font-black cursor-pointer">✖</button>
          </span>
        `).join("");
      }
    }

    window.addWebsiteCategory = async function() {
      const name_ta = document.getElementById("wc_new_cat_ta").value;
      const slug = document.getElementById("wc_new_cat_slug").value;
      const res = await fetch("/api/website/categories", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name_ta, slug })
      });
      const out = await res.json();
      alert(res.ok ? "✅ " + out.message : "❌ " + out.detail);
      if (res.ok) {
        document.getElementById("wc_new_cat_ta").value = "";
        document.getElementById("wc_new_cat_slug").value = "";
        loadWebCategories();
      }
    };

    window.deleteWebsiteCategory = async function(id) {
      if (!confirm("இந்த கேட்டகிரியை நீக்கலாமா?")) return;
      await fetch("/api/website/categories/" + id, { method: "DELETE" });
      loadWebCategories();
    };

    async function loadWebProducts() {
      const box = document.getElementById("webProductsList");
      const res = await fetch("/api/website/products?_t=" + Date.now());
      const out = await res.json();
      webProductsCache = out.data || [];

      if (!webProductsCache.length) {
        box.innerHTML = `<div class="p-4 text-slate-400 font-bold">நகைகள் ஏதும் இல்லை.</div>`;
        return;
      }

      box.innerHTML = webProductsCache.map(it => {
        const img = (it.images && it.images[0]) ? it.images[0] : "";
        const catOpts = webCategoriesCache.map(c => `<option value="${c.slug}" ${c.slug === it.category ? "selected" : ""}>${c.name_ta}</option>`).join("");
        return `
          <div class="p-3 rounded-xl border border-purple-200 bg-slate-50/60 space-y-2">
            <div class="flex gap-3">
              ${img ? `<img src="${img}" class="w-20 h-20 object-cover rounded-xl border">` : `<div class="w-20 h-20 bg-slate-200 rounded-xl flex items-center justify-center">No Img</div>`}
              <div class="flex-1 space-y-1">
                <div class="font-black text-purple-950">💎 ${it.product_code}</div>
                <input id="ep_title_${it.id}" value="${it.title || ""}" class="w-full p-1.5 border rounded font-bold">
                <select id="ep_cat_${it.id}" class="w-full p-1.5 border rounded">${catOpts}</select>
              </div>
            </div>
            <div class="grid grid-cols-3 gap-1.5">
              <div><span class="text-[10px] font-bold">Gross (g)</span><input id="ep_gross_${it.id}" type="number" step="0.001" value="${it.gross_weight || 0}" class="w-full p-1 border rounded"></div>
              <div><span class="text-[10px] font-bold">Net (g)</span><input id="ep_net_${it.id}" type="number" step="0.001" value="${it.net_weight || 0}" class="w-full p-1 border rounded"></div>
              <div><span class="text-[10px] font-bold">Size</span><input id="ep_size_${it.id}" value="${it.size || ""}" class="w-full p-1 border rounded"></div>
              <div><span class="text-[10px] font-bold">சேதாரம் %</span><input id="ep_waste_${it.id}" type="number" step="0.1" value="${it.wastage_pct || 0}" class="w-full p-1 border rounded"></div>
              <div><span class="text-[10px] font-bold">செய்கூலி %</span><input id="ep_make_${it.id}" type="number" step="0.1" value="${it.making_pct || 0}" class="w-full p-1 border rounded"></div>
              <div><span class="text-[10px] font-bold">இதர ₹</span><input id="ep_other_${it.id}" type="number" value="${it.other_cost || 45}" class="w-full p-1 border rounded"></div>
            </div>
            <div class="grid grid-cols-2 gap-1.5">
              <input id="ep_who_${it.id}" value="${it.who_can_wear || ""}" placeholder="யார் அணியலாம்" class="p-1 border rounded">
              <input id="ep_files_${it.id}" type="file" multiple accept="image/*" class="p-1 border rounded bg-white text-[10px]">
            </div>
            <textarea id="ep_desc_${it.id}" rows="1" class="w-full p-1 border rounded">${it.description || ""}</textarea>
            <div class="flex gap-2">
              <button type="button" onclick="window.updateWebsiteProduct(${it.id})" class="flex-1 py-1.5 rounded-lg bg-purple-900 text-amber-300 font-black cursor-pointer">💾 சேமி</button>
              <button type="button" onclick="window.deleteWebsiteProduct(${it.id})" class="px-3 py-1.5 rounded-lg bg-rose-600 text-white font-bold cursor-pointer">🗑️</button>
            </div>
          </div>
        `;
      }).join("");
    }

    window.updateWebsiteProduct = async function(id) {
      const it = webProductsCache.find(x => x.id === id) || {};
      const fd = new FormData();
      fd.append("product_id", id);
      fd.append("product_code", it.product_code || "");
      fd.append("title", document.getElementById("ep_title_" + id).value);
      fd.append("category", document.getElementById("ep_cat_" + id).value);
      fd.append("gross_weight", document.getElementById("ep_gross_" + id).value);
      fd.append("net_weight", document.getElementById("ep_net_" + id).value);
      fd.append("size", document.getElementById("ep_size_" + id).value);
      fd.append("wastage_pct", document.getElementById("ep_waste_" + id).value);
      fd.append("making_pct", document.getElementById("ep_make_" + id).value);
      fd.append("other_cost", document.getElementById("ep_other_" + id).value);
      fd.append("who_can_wear", document.getElementById("ep_who_" + id).value);
      fd.append("description", document.getElementById("ep_desc_" + id).value);
      fd.append("existing_images_json", JSON.stringify(it.images || []));

      const fileInp = document.getElementById("ep_files_" + id);
      if (fileInp && fileInp.files) {
        Array.from(fileInp.files).slice(0, 4).forEach(f => fd.append("files", f));
      }

      const res = await fetch("/api/website/products/save", { method: "POST", body: fd });
      const out = await res.json();
      alert(res.ok ? "✅ " + out.message : "❌ " + out.detail);
      if (res.ok) loadWebProducts();
    };

    let webNewProductFiles = [];

    function renderWebNewProductImagePreviews() {
      const fileInp = document.getElementById("wn_files");
      if (!fileInp) return;

      let previewBox = document.getElementById("wn_files_preview_box");
      if (!previewBox) {
        previewBox = document.createElement("div");
        previewBox.id = "wn_files_preview_box";
        previewBox.className = "flex flex-wrap gap-2 mt-2";
        fileInp.insertAdjacentElement("afterend", previewBox);
      }

      if (webNewProductFiles.length === 0) {
        previewBox.innerHTML = `<span class="text-[11px] text-slate-500 font-bold">தேர்வு செய்த படங்கள்: 0 / 4 (ஒவ்வொன்றாக 4 படங்கள் வரை சேர்க்கலாம்)</span>`;
        return;
      }

      previewBox.innerHTML =
        `<div class="w-full text-[11px] font-black text-emerald-700">✅ தேர்வு செய்த படங்கள்: ${webNewProductFiles.length} / 4</div>` +
        webNewProductFiles.map((file, idx) => {
          const objUrl = URL.createObjectURL(file);
          return `
            <div class="relative w-16 h-16 rounded-xl border-2 border-purple-300 overflow-hidden bg-white shadow-xs">
              <img src="${objUrl}" class="w-full h-full object-cover" onload="URL.revokeObjectURL(this.src)">
              <button type="button" onclick="window.removeWebNewProductFile(${idx})" style="position:absolute;top:2px;right:2px;background:#dc2626;color:#fff;border:none;border-radius:999px;width:18px;height:18px;font-size:10px;font-weight:900;cursor:pointer;line-height:1;">✕</button>
            </div>
          `;
        }).join("");
    }

    window.removeWebNewProductFile = function(idx) {
      webNewProductFiles.splice(idx, 1);
      renderWebNewProductImagePreviews();
    };

    document.addEventListener("change", function(e) {
      if (!e.target || e.target.id !== "wn_files") return;
      const picked = Array.from(e.target.files || []);
      if (!picked.length) return;

      for (const f of picked) {
        if (webNewProductFiles.length >= 4) {
          alert("⚠️ அதிகபட்சம் 4 படங்கள் மட்டுமே சேர்க்க முடியும்!");
          break;
        }
        webNewProductFiles.push(f);
      }
      e.target.value = "";
      renderWebNewProductImagePreviews();
    });

    window.createNewWebsiteProduct = async function() {
      const fd = new FormData();
      fd.append("product_code", document.getElementById("wn_code").value);
      fd.append("title", document.getElementById("wn_title").value);
      fd.append("category", document.getElementById("wn_cat").value);
      fd.append("who_can_wear", document.getElementById("wn_who").value);
      fd.append("size", document.getElementById("wn_size").value);
      fd.append("gross_weight", document.getElementById("wn_gross").value);
      fd.append("net_weight", document.getElementById("wn_net").value);
      fd.append("wastage_pct", document.getElementById("wn_waste").value);
      fd.append("making_pct", document.getElementById("wn_make").value);
      fd.append("other_cost", document.getElementById("wn_other").value);
      fd.append("description", document.getElementById("wn_desc").value);

      const fileInp = document.getElementById("wn_files");
      const filesToSend = webNewProductFiles.length > 0
        ? webNewProductFiles.slice(0, 4)
        : (fileInp && fileInp.files ? Array.from(fileInp.files).slice(0, 4) : []);

      if (filesToSend.length === 0) {
        return alert("📸 குறைந்தது 1 நகைப் புகைப்படத்தையாவது தேர்வு செய்யவும்!");
      }

      filesToSend.forEach(f => fd.append("files", f));

      const res = await fetch("/api/website/products/save", { method: "POST", body: fd });
      const out = await res.json();
      alert(res.ok ? "🎉 " + out.message : "❌ " + out.detail);
      if (res.ok) {
        document.getElementById("wn_code").value = "";
        document.getElementById("wn_title").value = "";
        if (fileInp) fileInp.value = "";
        webNewProductFiles = [];
        renderWebNewProductImagePreviews();
        window.switchWebsiteCmsTab("ITEMS");
      }
    };

    window.deleteWebsiteProduct = async function(id) {
      if (!confirm("இந்த நகையை இணையதளத்திலிருந்து நீக்கலாமா?")) return;
      await fetch("/api/website/products/" + id, { method: "DELETE" });
      loadWebProducts();
    };

    async function loadWebLeads() {
      const tbody = document.getElementById("wc_leads_tbody");
      const res = await fetch("/api/website/leads?_t=" + Date.now());
      const out = await res.json();
      const rows = out.data || [];
      tbody.innerHTML = rows.length
        ? rows.map(r => `<tr><td class="p-2">${String(r.created_at || "").slice(0, 10)}</td><td class="p-2 font-bold">${r.lead_type || "-"}</td><td class="p-2">${r.customer_name || "-"}</td><td class="p-2 font-bold text-purple-900">${r.phone || "-"}</td><td class="p-2">${r.location || "-"}</td><td class="p-2">${r.service_or_budget || ""} ${r.message || ""}</td></tr>`).join("")
        : `<tr><td colspan="6" class="p-4 text-center text-slate-400">விசாரணைகள் ஏதும் இல்லை</td></tr>`;
    }

    let _cmsObsTimer = null;
    const obs = new MutationObserver(() => {
      if (_cmsObsTimer) return;
      _cmsObsTimer = setTimeout(() => {
        _cmsObsTimer = null;
        injectWebsiteCmsPermissionCheckbox();
        injectWebsiteMenuButton();
      }, 450);
    });
    obs.observe(document.body, { childList: true, subtree: true });
    setTimeout(() => {
      injectWebsiteCmsPermissionCheckbox();
      injectWebsiteMenuButton();
    }, 500);
  })();

// ===== Extracted from index.html (Lines 21851 - 21878) =====
  (function initRmsSpeedBooster() {
    if (window._rmsSpeedBoostReady) return;
    window._rmsSpeedBoostReady = true;

    // Refresh பொத்தானை அழுத்தும்போது மட்டும் force_refresh=1 அனுப்புதல்
    document.addEventListener("click", function(e) {
      const btn = e.target.closest("button");
      if (!btn) return;
      const t = (btn.innerText || "").trim();
      if (t.includes("Refresh") && btn.closest("div")?.innerText?.includes("RMS")) {
        window._rmsForceNextFetch = true;
      }
    }, true);

    const origFetch = window.fetch.bind(window);
    window.fetch = function(resource, config) {
      let urlStr = typeof resource === "string" ? resource : (resource?.url || "");
      if (urlStr.includes("/api/rms/portfolio") && window._rmsForceNextFetch) {
        window._rmsForceNextFetch = false;
        const sep = urlStr.includes("?") ? "&" : "?";
        urlStr += sep + "force_refresh=1";
        if (typeof resource === "string") resource = urlStr;
      }
      return origFetch(resource, config);
    };
  })();

// ===== Extracted from index.html (Lines 21880 - 21983) =====
  (function initHqApprovalStabilityShield() {
    if (window._hqApprovalShieldReady) return;
    window._hqApprovalShieldReady = true;

    const latestSeqByEndpoint = new Map();
    const lastGoodResponseByEndpoint = new Map();
    const origFetch = window.fetch.bind(window);

    function getEndpointKey(urlStr) {
      try {
        const u = new URL(urlStr, window.location.origin);
        return u.pathname;
      } catch (e) {
        return urlStr.split("?")[0];
      }
    }

    window.fetch = async function(resource, config = {}) {
      const urlStr = typeof resource === "string" ? resource : (resource?.url || "");
      const method = String(config?.method || "GET").toUpperCase();
      const isHqPendingGet =
        method === "GET" &&
        (urlStr.includes("/api/hq/pending-") || urlStr.includes("/api/hq/all-pending-approvals"));

      // 1. ஒரே API-க்குப் பழைய கோரிக்கை தாமதமாக வந்து புதிய தரவை அழிப்பதைத் தடுத்தல் (Race Condition Guard)
      if (isHqPendingGet) {
        const key = getEndpointKey(urlStr);
        const seq = (latestSeqByEndpoint.get(key) || 0) + 1;
        latestSeqByEndpoint.set(key, seq);

        try {
          const resp = await origFetch(resource, config);
          if (!resp.ok) {
            if (lastGoodResponseByEndpoint.has(key)) {
              return new Response(lastGoodResponseByEndpoint.get(key), {
                status: 200,
                headers: { "Content-Type": "application/json" }
              });
            }
            return resp;
          }

          const rawText = await resp.text();
          // புதிய அழைப்பு ஏற்கனவே முடிந்திருந்தால், பழைய பதிலை நிராகரித்து புதியதையே தருதல்
          if (seq < latestSeqByEndpoint.get(key) && lastGoodResponseByEndpoint.has(key)) {
            return new Response(lastGoodResponseByEndpoint.get(key), {
              status: 200,
              headers: { "Content-Type": "application/json" }
            });
          }

          lastGoodResponseByEndpoint.set(key, rawText);
          return new Response(rawText, {
            status: resp.status,
            headers: { "Content-Type": "application/json" }
          });
        } catch (err) {
          if (lastGoodResponseByEndpoint.has(key)) {
            return new Response(lastGoodResponseByEndpoint.get(key), {
              status: 200,
              headers: { "Content-Type": "application/json" }
            });
          }
          throw err;
        }
      }

      // 2. Approve / Reject செய்தவுடன் Cache-ஐப் புதுப்பித்தல்
      const isHqActionPost =
        method === "POST" &&
        (urlStr.includes("/api/hq/approve-") ||
          urlStr.includes("/api/hq/process-") ||
          urlStr.includes("/api/hq/packets/") ||
          urlStr.includes("/api/rms/loan/") ||
          urlStr.includes("/api/assets/movement/"));

      const response = await origFetch(resource, config);
      if (isHqActionPost && response.ok) {
        lastGoodResponseByEndpoint.clear();
      }
      return response;
    };

    // 3. Approve / Reject பொத்தானை அழுத்தியவுடன் அந்த வரியை உடனே மங்கலாக்கி இரட்டைக் கிளிக்கைத் தடுத்தல்
    document.addEventListener("click", function(e) {
      const btn = e.target.closest("button");
      if (!btn) return;
      const t = (btn.innerText || "").trim();
      if (
        (t.includes("Approve") || t.includes("Reject") || t.includes("ஒப்புதல்") || t.includes("நிராகரி")) &&
        !t.includes("சிறப்பு Approve") &&
        !t.includes("HQ Approvals") &&
        !t.includes("பட்டுவாடா செய்")
      ) {
        const row = btn.closest("tr");
        if (row && row.closest("table")) {
          row.style.opacity = "0.45";
          row.style.pointerEvents = "none";
        }
      }
    }, true);
  })();

// ===== Extracted from index.html (Lines 21985 - 22014) =====
  (function initLtvDeviationClickLock() {
    if (window._ltvClickLockReady) return;
    window._ltvClickLockReady = true;

    let inFlightLtvRequest = false;
    const origFetch = window.fetch.bind(window);

    window.fetch = async function(resource, config = {}) {
      const urlStr = typeof resource === "string" ? resource : (resource?.url || "");
      const method = String(config?.method || "GET").toUpperCase();

      if (urlStr.includes("/api/loan/request-deviation") && method === "POST") {
        if (inFlightLtvRequest) {
          return new Response(
            JSON.stringify({ status: "success", message: "⏳ கோரிக்கை ஏற்கனவே அனுப்பப்படுகிறது..." }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        inFlightLtvRequest = true;
        try {
          return await origFetch(resource, config);
        } finally {
          setTimeout(() => { inFlightLtvRequest = false; }, 3000);
        }
      }
      return origFetch(resource, config);
    };
  })();

// ===== Extracted from index.html (Lines 22016 - 22120) =====
  (function initEnterpriseSpeedAndDedupeShield() {
    if (window._enterpriseShieldInstalled) return;
    window._enterpriseShieldInstalled = true;

    const origFetch = window.fetch.bind(window);
    const inFlightGets = new Map();
    const recentPosts = new Map();
    let lastClickedBtn = null;
    let lastClickTime = 0;

    // 1. எந்தவொரு Submit / Action பொத்தானையும் அழுத்தியவுடன் தற்காலிகமாகப் பூட்டுதல்
    document.addEventListener("click", function(e) {
      const btn = e.target.closest("button");
      if (!btn || btn.disabled) return;
      const txt = (btn.innerText || "").trim();
      // Navigation / Close / Refresh / Tab பொத்தான்களைத் தவிர்த்து மற்ற Action பொத்தான்களைப் பூட்டுதல்
      const isActionBtn = /(சேமி|அனுப்பு|உருவாக்கு|Approve|Reject|Submit|Save|Send|Release|Confirm|ஒப்புதல்|விண்ணப்பி|வேவர்|Deviation)/i.test(txt);
      if (isActionBtn) {
        lastClickedBtn = btn;
        lastClickTime = Date.now();
        if (btn.dataset.busyLock === "1") {
          e.preventDefault();
          e.stopImmediatePropagation();
          return;
        }
        btn.dataset.busyLock = "1";
        btn.dataset.origHtml = btn.innerHTML;
        btn.style.opacity = "0.65";
        btn.style.pointerEvents = "none";
        setTimeout(() => {
          if (btn.dataset.busyLock === "1") {
            btn.dataset.busyLock = "0";
            btn.style.opacity = "";
            btn.style.pointerEvents = "";
          }
        }, 4000);
      }
    }, true);

    function releaseLastButton() {
      if (lastClickedBtn && lastClickedBtn.dataset.busyLock === "1") {
        lastClickedBtn.dataset.busyLock = "0";
        lastClickedBtn.style.opacity = "";
        lastClickedBtn.style.pointerEvents = "";
      }
    }

    window.fetch = async function(resource, config = {}) {
      const urlStr = typeof resource === "string" ? resource : (resource?.url || "");
      const method = String(config?.method || "GET").toUpperCase();

      // 2. POST / PUT / DELETE கோரிக்கைகளுக்கு 5 வினாடி Duplicate தடுப்பு (Idempotency)
      if (["POST", "PUT", "DELETE"].includes(method) && urlStr.includes("/api/")) {
        const bodyKey = typeof config?.body === "string" ? config.body : (config?.body instanceof FormData ? "FORMDATA" : "");
        const postSig = `${method}:${urlStr.split("?")[0]}:${bodyKey}`;
        const now = Date.now();

        if (recentPosts.has(postSig)) {
          const prevEntry = recentPosts.get(postSig);
          if ((now - prevEntry.ts) < 5000) {
            // ஏற்கனவே இதே கோரிக்கை ஓடிக்கொண்டிருந்தால் அதன் பதிலையே காத்திருந்து தருதல்
            if (prevEntry.promise) {
              const sharedResp = await prevEntry.promise;
              return sharedResp.clone();
            }
            return new Response(
              JSON.stringify({ status: "success", message: "⏳ கோரிக்கை ஏற்கனவே செயல்படுத்தப்பட்டது!" }),
              { status: 200, headers: { "Content-Type": "application/json" } }
            );
          }
        }

        const reqPromise = origFetch(resource, config).finally(() => {
          releaseLastButton();
          setTimeout(() => {
            const cur = recentPosts.get(postSig);
            if (cur && cur.ts === now) recentPosts.delete(postSig);
          }, 4500);
        });

        recentPosts.set(postSig, { ts: now, promise: reqPromise });
        const finalResp = await reqPromise;
        return finalResp.clone();
      }

      // 3. ஒரே நேரத்தில் ஒரே GET API பல முறை அழைக்கப்பட்டால் ஒன்றாக இணைத்தல் (Deduplication)
      if (method === "GET" && urlStr.includes("/api/")) {
        const cleanUrl = urlStr.replace(/([?&])(_t|t)=\d+&?/g, "$1").replace(/[?&]$/, "");
        if (inFlightGets.has(cleanUrl)) {
          const sharedGet = await inFlightGets.get(cleanUrl);
          return sharedGet.clone();
        }
        const getPromise = origFetch(resource, config).finally(() => {
          inFlightGets.delete(cleanUrl);
        });
        inFlightGets.set(cleanUrl, getPromise);
        const res = await getPromise;
        return res.clone();
      }

      return origFetch(resource, config);
    };
  })();

// ===== Extracted from index.html (Lines 22122 - 22162) =====
  (function initAutoImageCompressor() {
    if (window._imgCompressReady) return;
    window._imgCompressReady = true;

    const origReadAsDataURL = FileReader.prototype.readAsDataURL;
    FileReader.prototype.readAsDataURL = function(file) {
      if (file && file.type && file.type.startsWith("image/") && file.size > 150000) {
        const readerInstance = this;
        const img = new Image();
        const url = URL.createObjectURL(file);
        img.onload = function() {
          URL.revokeObjectURL(url);
          const maxDim = 900;
          let w = img.width, h = img.height;
          if (w > maxDim || h > maxDim) {
            if (w > h) { h = Math.round((h * maxDim) / w); w = maxDim; }
            else { w = Math.round((w * maxDim) / h); h = maxDim; }
          }
          const canvas = document.createElement("canvas");
          canvas.width = w;
          canvas.height = h;
          const ctx = canvas.getContext("2d");
          ctx.drawImage(img, 0, 0, w, h);
          const compressedDataUrl = canvas.toDataURL("image/jpeg", 0.68);
          Object.defineProperty(readerInstance, "result", { value: compressedDataUrl });
          if (typeof readerInstance.onload === "function") {
            readerInstance.onload({ target: readerInstance });
          }
          readerInstance.dispatchEvent(new Event("load"));
        };
        img.onerror = function() {
          origReadAsDataURL.call(readerInstance, file);
        };
        img.src = url;
        return;
      }
      return origReadAsDataURL.call(this, file);
    };
  })();

// ===== Extracted from index.html (Lines 22164 - 22233) =====
  (function fixCompleteLogoutAndBackGuard() {
    function hasValidSession() {
      return Boolean(
        localStorage.getItem('gold_app_user') ||
        sessionStorage.getItem('gold_app_user') ||
        (window.name && window.name.startsWith('MSG_RMS_USER:'))
      );
    }

    function enforceLoggedOutScreen() {
      if (hasValidSession()) return;
      window.currentUser = null;
      const mainDash = document.getElementById('mainDashboard');
      const loginScr = document.getElementById('loginScreen');
      if (mainDash && !mainDash.classList.contains('hidden')) {
        mainDash.classList.add('hidden');
      }
      if (loginScr && loginScr.classList.contains('hidden')) {
        loginScr.classList.remove('hidden');
      }
    }

    const origShowDash = window.showDashboard;
    if (typeof origShowDash === 'function') {
      window.showDashboard = function() {
        const mainDash = document.getElementById('mainDashboard');
        const loginScr = document.getElementById('loginScreen');
        if (mainDash) {
          mainDash.style.removeProperty('display');
          mainDash.classList.remove('hidden');
        }
        if (loginScr) loginScr.classList.add('hidden');
        return origShowDash.apply(this, arguments);
      };
    }

    function clearAllSessionDataAndLogout() {
      const keys = ['gold_app_user', 'currentUser', 'user', 'staff_user', 'mg_user', 'gold_app_tab_active', 'gold_app_page_refreshing'];
      keys.forEach(k => {
        try { localStorage.removeItem(k); } catch (e) {}
        try { sessionStorage.removeItem(k); } catch (e) {}
      });
      try { window.name = ''; } catch (e) {}
      try { window.currentUser = null; } catch (e) {}

      enforceLoggedOutScreen();
      window.location.replace('/?logout=' + Date.now());
    }

    window.handleLogout = clearAllSessionDataAndLogout;

    // Back / Forward / Tab Switch எது நடந்தாலும் உடனே Session சரிபார்த்தல்
    window.addEventListener('pageshow', enforceLoggedOutScreen);
    window.addEventListener('popstate', enforceLoggedOutScreen);
    window.addEventListener('focus', enforceLoggedOutScreen);
    setInterval(enforceLoggedOutScreen, 500);

    document.addEventListener('click', function(e) {
      const btn = e.target.closest('button');
      if (!btn) return;
      const txt = (btn.innerText || '').trim().toLowerCase();
      if (txt === 'logout' || txt === 'வெளியேறு' || txt.includes('logout') || txt.includes('வெளியேறு')) {
        e.preventDefault();
        e.stopImmediatePropagation();
        clearAllSessionDataAndLogout();
      }
    }, true);
  })();

// ===== Extracted from index.html (Lines 22296 - 22485) =====
  (function initOtherIncomeModule() {
    if (window._otherIncomeModuleReady) return;
    window._otherIncomeModuleReady = true;

    // 1. கவுண்ட்டரில் 'செலவுப் பதிவு (Expenses)' பொத்தானுக்கு அருகில் '💵 வரவுப் பதிவு (Income)' பொத்தான் சேர்த்தல்
    function injectCounterIncomeButton() {
      if (document.getElementById('btnOpenOtherIncomeModal')) return;
      const counterTab = document.getElementById('counterTab');
      if (!counterTab) return;

      const btns = Array.from(counterTab.querySelectorAll('button'));
      const expBtn = btns.find(b => {
        const t = (b.textContent || '').trim();
        return t.includes('Expenses') || t.includes('செலவுப் பதிவு');
      });
      if (!expBtn) return;

      const incBtn = document.createElement('button');
      incBtn.type = 'button';
      incBtn.id = 'btnOpenOtherIncomeModal';
      incBtn.className = expBtn.className;
      incBtn.style.cssText = 'background-color:#059669; color:#ffffff; border:1.5px solid #047857; font-weight:800; cursor:pointer;';
      incBtn.innerHTML = '💵 வரவுப் பதிவு (Income)';
      incBtn.onclick = () => window.openOtherIncomeModal();
      expBtn.insertAdjacentElement('afterend', incBtn);
    }

    // 2. HQ Approvals பக்கத்தில் 'இதர வரவு ஒப்புதல்' பகுதி சேர்த்தல்
    function injectHqIncomeApprovalSection() {
      if (document.getElementById('hqPendingOtherIncomesSection')) return;
      const expTbody = document.getElementById('pendingExpensesTableBody');
      if (!expTbody) return;
      const expBox = expTbody.closest('div.space-y-2') || expTbody.closest('div.bg-white');
      if (!expBox) return;

      const sec = document.createElement('div');
      sec.id = 'hqPendingOtherIncomesSection';
      sec.className = 'bg-white p-4 rounded-2xl border-2 border-emerald-300 shadow-xs space-y-2 mt-4';
      sec.innerHTML = `
        <div class="flex justify-between items-center border-b border-emerald-100 pb-2">
          <h3 class="text-sm font-black text-emerald-900">💵 கிளை இதர வரவு / வருமான ஒப்புதல்கள் (Pending Other Incomes - Cash)</h3>
          <button type="button" onclick="window.loadHqPendingOtherIncomes()" class="px-3 py-1 bg-emerald-100 hover:bg-emerald-200 text-emerald-950 rounded-xl text-xs font-black cursor-pointer">🔄 புதுப்பி</button>
        </div>
        <div class="overflow-x-auto border border-emerald-200 rounded-xl">
          <table class="w-full text-xs text-left">
            <thead class="bg-emerald-50 text-emerald-950 border-b border-emerald-200">
              <tr>
                <th class="p-2.5 font-bold">கிளை & தேதி</th>
                <th class="p-2.5 font-bold">வருமானத் தலைப்பு</th>
                <th class="p-2.5 font-bold">குறிப்பு</th>
                <th class="p-2.5 text-right font-bold">ரொக்கம் (₹)</th>
                <th class="p-2.5 text-center font-bold">HO செயல்</th>
              </tr>
            </thead>
            <tbody id="pendingOtherIncomesTableBody" class="divide-y divide-emerald-100 text-slate-700">
              <tr><td colspan="5" class="p-4 text-center text-slate-400">ஏற்றப்படுகிறது...</td></tr>
            </tbody>
          </table>
        </div>
      `;
      expBox.insertAdjacentElement('afterend', sec);
      window.loadHqPendingOtherIncomes();
    }

    window.openOtherIncomeModal = function() {
      const m = document.getElementById('branchOtherIncomeModal');
      if (!m) return;
      m.classList.remove('hidden');
      m.style.display = 'flex';
      window.loadBranchOtherIncomes();
    };

    window.closeOtherIncomeModal = function() {
      const m = document.getElementById('branchOtherIncomeModal');
      if (m) { m.classList.add('hidden'); m.style.display = 'none'; }
    };

    window.submitBranchOtherIncome = async function() {
      const head = document.getElementById('inc_other_head')?.value || '';
      const amt = parseFloat(document.getElementById('inc_other_amount')?.value) || 0;
      const rem = (document.getElementById('inc_other_remarks')?.value || '').trim();
      const branchId = parseInt(document.getElementById('active_branch_id')?.value) || window.currentUser?.branch_id || 1;
      const txnDate = document.getElementById('txn_date')?.value || new Date().toISOString().split('T')[0];

      if (amt <= 0) return alert('சரியான ரொக்கத் தொகையை உள்ளிடவும்.');
      if (!rem) return alert('விவரம் / குறிப்பைக் கட்டாயம் உள்ளிடவும்.');

      const res = await fetch('/api/branch/income/create', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          branch_id: branchId,
          txn_date: txnDate,
          income_head: head,
          amount: amt,
          remarks: rem,
          staff_id: window.currentUser?.id || 1
        })
      });
      const out = await res.json();
      alert(res.ok ? '✅ ' + out.message : '❌ ' + (out.detail || 'பிழை'));
      if (res.ok) {
        document.getElementById('inc_other_amount').value = '';
        document.getElementById('inc_other_remarks').value = '';
        window.loadBranchOtherIncomes();
      }
    };

    window.loadBranchOtherIncomes = async function() {
      const tbody = document.getElementById('branchOtherIncomeTbody');
      if (!tbody) return;
      const branchId = parseInt(document.getElementById('active_branch_id')?.value) || window.currentUser?.branch_id || 1;
      const txnDate = document.getElementById('txn_date')?.value || new Date().toISOString().split('T')[0];

      try {
        const res = await fetch(`/api/branch/incomes?branch_id=${branchId}&date_str=${txnDate}&t=${Date.now()}`);
        const out = await res.json();
        const rows = out.data || [];
        if (!rows.length) {
          tbody.innerHTML = `<tr><td colspan="4" class="p-4 text-center text-slate-400 font-bold">இன்று இதர வரவுப் பதிவுகள் ஏதுமில்லை</td></tr>`;
          return;
        }
        tbody.innerHTML = rows.map(r => {
          const st = r.status || 'PENDING';
          const badge = st === 'APPROVED'
            ? `<span class="px-2 py-0.5 bg-emerald-100 text-emerald-900 rounded font-black text-[10px]">✅ APPROVED</span>`
            : (st === 'REJECTED'
              ? `<span class="px-2 py-0.5 bg-rose-100 text-rose-900 rounded font-black text-[10px]">❌ REJECTED</span>`
              : `<span class="px-2 py-0.5 bg-amber-100 text-amber-950 rounded font-black text-[10px]">⏳ HO PENDING</span>`);
          return `
            <tr>
              <td class="p-2 font-bold text-emerald-950">${r.income_head}</td>
              <td class="p-2 text-slate-600">${r.remarks || '-'}</td>
              <td class="p-2 text-right font-mono font-black text-emerald-700">₹ ${Number(r.amount || 0).toLocaleString('en-IN', { minimumFractionDigits: 2 })}</td>
              <td class="p-2 text-center">${badge}</td>
            </tr>
          `;
        }).join('');
      } catch (e) {}
    };

    window.loadHqPendingOtherIncomes = async function() {
      const tbody = document.getElementById('pendingOtherIncomesTableBody');
      if (!tbody) return;
      try {
        const res = await fetch('/api/hq/pending-incomes?t=' + Date.now());
        const out = await res.json();
        const rows = out.data || [];
        if (!rows.length) {
          tbody.innerHTML = `<tr><td colspan="5" class="p-4 text-center text-slate-400 font-semibold">நிலுவையில் உள்ள இதர வரவுப் பதிவுகள் இல்லை</td></tr>`;
          return;
        }
        tbody.innerHTML = rows.map(r => `
          <tr>
            <td class="p-2.5 font-bold text-brand-violet">${r.branch_name}<br><span class="font-mono text-[10px] text-slate-500">${r.txn_date}</span></td>
            <td class="p-2.5 font-bold text-emerald-950">${r.income_head}</td>
            <td class="p-2.5">${r.remarks || '-'}</td>
            <td class="p-2.5 text-right font-mono font-black text-emerald-700">₹ ${Number(r.amount || 0).toLocaleString('en-IN', { minimumFractionDigits: 2 })}</td>
            <td class="p-2.5 text-center space-x-1 whitespace-nowrap">
              <button type="button" onclick="window.decideHqOtherIncome(${r.id}, 'APPROVE')" style="background-color:#059669;color:#fff;" class="px-3 py-1 rounded-lg font-black text-[11px] shadow cursor-pointer">✓ Approve</button>
              <button type="button" onclick="window.decideHqOtherIncome(${r.id}, 'REJECT')" style="background-color:#dc2626;color:#fff;" class="px-2.5 py-1 rounded-lg font-bold text-[11px] cursor-pointer">✕ Reject</button>
            </td>
          </tr>
        `).join('');
      } catch (e) {}
    };

    window.decideHqOtherIncome = async function(id, action) {
      if (!confirm(action === 'APPROVE' ? 'இந்த இதர வரவுக்கு HO ஒப்புதல் அளிக்கவா?' : 'இந்த இதர வரவை நிராகரிக்கவா?')) return;
      const res = await fetch('/api/hq/approve-income', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ income_id: id, action: action, admin_id: window.currentUser?.id || 1 })
      });
      const out = await res.json();
      alert(out.message || 'நிறைவேற்றப்பட்டது');
      window.loadHqPendingOtherIncomes();
    };

    setInterval(() => {
      injectCounterIncomeButton();
      injectHqIncomeApprovalSection();
    }, 1000);
    setTimeout(() => {
      injectCounterIncomeButton();
      injectHqIncomeApprovalSection();
    }, 500);
  })();

// ===== Extracted from index.html (Lines 22555 - 23031) =====
  (function initEnterpriseAgentIntegration() {
    if (window._enterpriseAgentInitDone) return;
    window._enterpriseAgentInitDone = true;

    let hqAgentsCache = [];
    let hqRulesCache = [];
    let hqPayoutPreviewData = [];
    let hqSchemesCache = { gss_schemes: [], rd_schemes: [] };

    function escHtml(str) {
      return String(str || '').replace(/[&<>"']/g, m => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]));
    }

    // 1. கவுண்ட்டரில் '🤝 ஏஜென்ட் லீடுகள்' பொத்தான் & '/agent' இணைப்பு சேர்த்தல்
    function injectBranchAgentCounterButton() {
      if (document.getElementById('btnOpenBranchAgentLeads')) return;
      const counterTab = document.getElementById('counterTab');
      if (!counterTab) return;

      const btns = Array.from(counterTab.querySelectorAll('button'));
      const anchorBtn = btns.find(b => {
        const t = (b.textContent || '').trim();
        return t.includes('வரவுப் பதிவு') || t.includes('Expenses') || t.includes('செலவுப் பதிவு');
      });
      if (!anchorBtn) return;

      const agBtn = document.createElement('button');
      agBtn.type = 'button';
      agBtn.id = 'btnOpenBranchAgentLeads';
      agBtn.className = anchorBtn.className;
      agBtn.style.cssText = 'background:linear-gradient(135deg,#4c1d95,#723a91);color:#fde68a;border:1.5px solid #d4af37;font-weight:800;cursor:pointer;';
      agBtn.innerHTML = '🤝 ஏஜென்ட் லீடுகள் <span id="branchAgentLeadBadge" style="background:#ef4444;color:#fff;padding:1px 7px;border-radius:999px;font-size:10px;margin-left:4px;">0</span>';
      agBtn.onclick = () => window.openBranchAgentLeadsModal();
      anchorBtn.insertAdjacentElement('afterend', agBtn);

      window.refreshBranchAgentLeadCount();
    }

    window.refreshBranchAgentLeadCount = async function() {
      const badge = document.getElementById('branchAgentLeadBadge');
      if (!badge) return;
      const branchId = parseInt(document.getElementById('active_branch_id')?.value) || window.currentUser?.branch_id || 1;
      try {
        const res = await fetch(`/api/branch/agent-leads?branch_id=${branchId}&t=${Date.now()}`);
        const out = await res.json();
        const pendingCnt = (out.data || []).filter(x => x.status === 'NEW_LEAD' || x.status === 'IN_PROGRESS').length;
        badge.textContent = pendingCnt;
        badge.style.display = pendingCnt > 0 ? 'inline-block' : 'none';
      } catch (e) {}
    };

    window.openBranchAgentLeadsModal = function() {
      const m = document.getElementById('branchAgentLeadsModal');
      if (!m) return;
      m.classList.add('open');
      window.loadBranchAgentLeads();
    };

    window.closeBranchAgentLeadsModal = function() {
      const m = document.getElementById('branchAgentLeadsModal');
      if (m) m.classList.remove('open');
    };

    window.loadBranchAgentLeads = async function() {
      const tbody = document.getElementById('branchAgentLeadsTbody');
      if (!tbody) return;
      const branchId = parseInt(document.getElementById('active_branch_id')?.value) || window.currentUser?.branch_id || 1;

      try {
        const [res, schRes] = await Promise.all([
          fetch(`/api/branch/agent-leads?branch_id=${branchId}&t=${Date.now()}`),
          fetch(`/api/agent/schemes?t=${Date.now()}`)
        ]);
        const out = await res.json();
        const schOut = await schRes.json();
        const gssList = schOut.gss_schemes || [];
        const rdList = schOut.rd_schemes || [];

        const rows = out.data || [];
        const pendingCnt = rows.filter(x => x.status === 'NEW_LEAD' || x.status === 'IN_PROGRESS').length;
        const badge = document.getElementById('branchAgentLeadBadge');
        if (badge) {
          badge.textContent = pendingCnt;
          badge.style.display = pendingCnt > 0 ? 'inline-block' : 'none';
        }

        if (!rows.length) {
          tbody.innerHTML = '<tr><td colspan="4" style="padding:22px;text-align:center;color:#94a3b8;font-weight:700;">இந்தக் கிளைக்கு ஏஜென்ட் லீடுகள் ஏதுமில்லை</td></tr>';
          return;
        }

        tbody.innerHTML = rows.map(l => {
          const isDone = l.status === 'CONVERTED' || l.status === 'REJECTED';
          const custTypeBadge = l.is_existing_customer
            ? '<span class="ag-pill" style="background:#fef3c7;color:#92400e;">பழைய வாடிக்கையாளர்</span>'
            : '<span class="ag-pill" style="background:#d1fae5;color:#065f46;">புதிய வாடிக்கையாளர்</span>';

          const isSchemeProd = l.product_code === 'GSS_JOIN' || l.product_code === 'RD_JOIN';
          const sList = l.product_code === 'GSS_JOIN' ? gssList : rdList;
          const schemeSelectHtml = isSchemeProd
            ? `<select id="ag_sch_${l.id}" style="border:1px solid #723a91;background:#faf5ff;color:#4c1d95;font-weight:800;padding:5px 8px;border-radius:8px;font-size:11px;">
                 ${sList.map(s => `<option value="${s.id}" ${Number(s.id) === Number(l.scheme_id) ? 'selected' : ''}>திட்டம்: ${escHtml(s.scheme_name)}</option>`).join('')}
               </select>`
            : '';

          const actionHtml = isDone
            ? `<div style="font-weight:800;color:${l.status === 'CONVERTED' ? '#059669' : '#dc2626'};">
                 ${l.status === 'CONVERTED' ? '✅ CONVERTED (' + escHtml(l.business_ref_no) + ' | ₹' + Number(l.actual_business_value || 0).toLocaleString('en-IN') + ')' : '❌ REJECTED'}
               </div>
               <div style="font-size:11px;color:#64748b;">${escHtml(l.branch_remarks || '')}</div>`
            : `<div style="display:flex;flex-direction:column;gap:5px;min-width:230px;">
                 ${schemeSelectHtml}
                 <input type="text" id="ag_ref_${l.id}" placeholder="கடன் / ரசீது எண் (எ.கா: NGL/0120)" style="border:1px solid #cbd5e1;padding:5px 8px;border-radius:8px;font-size:11px;text-transform:uppercase;">
                 <input type="number" step="0.01" id="ag_val_${l.id}" value="${l.expected_amount_or_grams || ''}" placeholder="பிசினஸ் தொகை (₹) / கிராம்" style="border:1px solid #cbd5e1;padding:5px 8px;border-radius:8px;font-size:11px;">
                 <input type="text" id="ag_rem_${l.id}" placeholder="குறிப்பு (Remarks)" style="border:1px solid #cbd5e1;padding:5px 8px;border-radius:8px;font-size:11px;">
                 <div style="display:flex;gap:5px;">
                   <button type="button" onclick="window.processBranchAgentLead(${l.id}, 'CONVERT')" style="flex:1;background:#059669;color:#fff;border:none;padding:6px 8px;border-radius:8px;font-size:11px;font-weight:800;cursor:pointer;">✅ Convert</button>
                   <button type="button" onclick="window.processBranchAgentLead(${l.id}, 'REJECT')" style="background:#dc2626;color:#fff;border:none;padding:6px 9px;border-radius:8px;font-size:11px;font-weight:800;cursor:pointer;">✕</button>
                 </div>
               </div>`;

          return `
            <tr style="border-bottom:1px solid #f1f5f9;">
              <td style="padding:10px;vertical-align:top;">
                <b style="color:#4c1d95;">${escHtml(l.lead_code)}</b><br>
                <span style="font-weight:700;">${escHtml(l.agent_name)}</span> (${escHtml(l.agent_code)})<br>
                <span style="font-size:11px;color:#64748b;">📞 ${escHtml(l.agent_mobile)}</span>
              </td>
              <td style="padding:10px;vertical-align:top;">
                <b>${escHtml(l.customer_name)}</b> — <span style="color:#1d4ed8;font-weight:700;">${escHtml(l.mobile)}</span><br>
                ${custTypeBadge}<br>
                <span style="font-size:11px;color:#475569;">📍 ${escHtml(l.customer_address)}</span>
              </td>
              <td style="padding:10px;vertical-align:top;">
                <span class="ag-pill" style="background:#ede9fe;color:#5b21b6;">${escHtml(l.product_code)}</span>
                ${l.scheme_name ? '<br><span style="font-size:11px;color:#4c1d95;font-weight:800;">திட்டம்: ' + escHtml(l.scheme_name) + '</span>' : ''}<br>
                <b style="font-size:12px;">உத்தேசம்: ${Number(l.expected_amount_or_grams || 0).toLocaleString('en-IN')}</b>
              </td>
              <td style="padding:10px;vertical-align:top;">${actionHtml}</td>
            </tr>
          `;
        }).join('');
      } catch (e) {}
    };

    window.processBranchAgentLead = async function(leadId, action) {
      const refNo = (document.getElementById(`ag_ref_${leadId}`)?.value || '').trim();
      const val = parseFloat(document.getElementById(`ag_val_${leadId}`)?.value) || 0;
      const rem = (document.getElementById(`ag_rem_${leadId}`)?.value || '').trim();

      if (action === 'CONVERT' && (!refNo || val <= 0)) {
        return alert('பிசினஸ் கடன்/ரசீது எண் மற்றும் சரியான தொகை/கிராம் அளவை உள்ளிடவும்.');
      }
      if (!confirm(action === 'CONVERT' ? 'இந்த லீடை பிசினஸாக உறுதி செய்யவா?' : 'இந்த லீடை நிராகரிக்கவா?')) return;

      const res = await fetch('/api/branch/agent-lead/convert', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          lead_id: leadId,
          action: action,
          scheme_id: document.getElementById(`ag_sch_${leadId}`)?.value || null,
          business_ref_no: refNo,
          actual_business_value: val,
          branch_remarks: rem,
          staff_id: window.currentUser?.id || 1
        })
      });
      const out = await res.json();
      alert(res.ok ? out.message : '❌ ' + (out.detail || 'பிழை'));
      if (res.ok) window.loadBranchAgentLeads();
    };

    // 2. HQ Approvals பக்கத்தில் '👑 ஏஜென்ட் மேலாண்மை & 5-ம் தேதி 50/50 பட்டுவாடா மையம்' சேர்த்தல்
    function injectHqAgentCommandHub() {
      if (document.getElementById('hqEnterpriseAgentHub')) return;
      const anchor = document.getElementById('hqPendingOtherIncomesSection')
        || document.getElementById('pendingExpensesTableBody')?.closest('div.space-y-2')
        || document.getElementById('pendingExpensesTableBody')?.closest('div.bg-white');
      if (!anchor) return;

      const curYm = new Date().toISOString().slice(0, 7);
      const sec = document.createElement('div');
      sec.id = 'hqEnterpriseAgentHub';
      sec.style.cssText = 'background:#ffffff;border:2px solid #723a91;border-radius:20px;padding:18px;margin-top:18px;box-shadow:0 6px 20px rgba(76,29,149,0.08);';
      sec.innerHTML = `
        <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:10px;border-bottom:2px solid #f3e8ff;padding-bottom:12px;margin-bottom:14px;">
          <div>
            <h3 style="font-size:15px;font-weight:900;color:#4c1d95;margin:0;">👑 ஏஜென்ட் நெட்வொர்க், கமிஷன் விதிகள் & 5-ம் தேதி 50/50 பட்டுவாடா மையம்</h3>
            <p style="font-size:11px;color:#64748b;margin:2px 0 0;">பதிவுக் கட்டணம் ₹500 + GST (₹590) சரிபார்ப்பு | 4-நிலை கமிஷன் | மாதாந்திர 5-ம் தேதி பட்டுவாடா</p>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;">
            <a href="/agent" target="_blank" style="background:#fef3c7;color:#78350f;border:1px solid #f59e0b;padding:6px 12px;border-radius:10px;font-size:11px;font-weight:900;text-decoration:none;">🔗 ஏஜென்ட் போர்ட்டல் (/agent)</a>
            <button type="button" onclick="window.loadHqAgentHubData()" style="background:#f3e8ff;color:#4c1d95;border:none;padding:6px 12px;border-radius:10px;font-size:11px;font-weight:800;cursor:pointer;">🔄 புதுப்பி</button>
          </div>
        </div>

        <div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px;">
          <button type="button" id="hqAgTabBtn_AGENTS" onclick="window.switchHqAgentTab('AGENTS')" class="ag-tab-btn active">1. ஏஜென்ட் ஒப்புதல் & பட்டியல்</button>
          <button type="button" id="hqAgTabBtn_RULES" onclick="window.switchHqAgentTab('RULES')" class="ag-tab-btn">2. புராடக்ட் கமிஷன் & கிளைப் புள்ளிகள்</button>
          <button type="button" id="hqAgTabBtn_PAYOUT" onclick="window.switchHqAgentTab('PAYOUT')" class="ag-tab-btn">3. 5-ம் தேதி 50/50 பட்டுவாடா</button>
        </div>

        <!-- TAB 1: AGENTS -->
        <div id="hqAgPane_AGENTS" style="overflow-x:auto;border:1px solid #e2e8f0;border-radius:12px;">
          <table style="width:100%;border-collapse:collapse;font-size:12px;text-align:left;">
            <thead style="background:#faf5ff;color:#4c1d95;">
              <tr>
                <th style="padding:9px;">ஏஜென்ட் விபரம்</th>
                <th style="padding:9px;">PAN & அடையாள எண்</th>
                <th style="padding:9px;">வங்கிக் கணக்கு</th>
                <th style="padding:9px;">₹590 கட்டணம் & ஆவணம்</th>
                <th style="padding:9px;text-align:center;">நிலை & நடவடிக்கை</th>
              </tr>
            </thead>
            <tbody id="hqAgentsListTbody">
              <tr><td colspan="5" style="padding:16px;text-align:center;color:#94a3b8;">ஏற்றப்படுகிறது...</td></tr>
            </tbody>
          </table>
        </div>

        <!-- TAB 2: COMMISSION RULES -->
        <div id="hqAgPane_RULES" style="display:none;overflow-x:auto;border:1px solid #e2e8f0;border-radius:12px;">
          <table style="width:100%;border-collapse:collapse;font-size:12px;text-align:left;">
            <thead style="background:#faf5ff;color:#4c1d95;">
              <tr>
                <th style="padding:8px;">புராடக்ட்</th>
                <th style="padding:8px;">முறை</th>
                <th style="padding:8px;">Level 1</th>
                <th style="padding:8px;">Level 2</th>
                <th style="padding:8px;">Level 3</th>
                <th style="padding:8px;">Level 4</th>
                <th style="padding:8px;">Team %</th>
                <th style="padding:8px;">கிளை புள்ளிகள்</th>
                <th style="padding:8px;">சேமி</th>
              </tr>
            </thead>
            <tbody id="hqAgentRulesTbody"></tbody>
          </table>
        </div>

        <!-- TAB 3: 5TH DATE 50/50 PAYOUT -->
        <div id="hqAgPane_PAYOUT" style="display:none;">
          <div style="display:flex;flex-wrap:wrap;gap:10px;align-items:center;background:#fffbeb;border:1px solid #f59e0b;padding:12px;border-radius:12px;margin-bottom:12px;font-size:12px;">
            <b>பட்டுவாடா கணக்கு மாதம் (Business Month):</b>
            <input type="month" id="hqAgentPayoutMonth" value="${curYm}" style="border:1px solid #cbd5e1;padding:5px 10px;border-radius:8px;font-weight:800;">
            <button type="button" onclick="window.previewHqAgentPayouts()" style="background:#4c1d95;color:#fde68a;border:none;padding:7px 14px;border-radius:8px;font-weight:800;cursor:pointer;">🔍 50/50 கணக்கிடு</button>
            <span style="color:#78350f;">(முந்தைய மாத 50% மீதி + தேர்வு செய்த மாத 50% முதல் பங்கு = 5-ம் தேதி பட்டுவாடா)</span>
          </div>
          <div style="overflow-x:auto;border:1px solid #e2e8f0;border-radius:12px;">
            <table style="width:100%;border-collapse:collapse;font-size:12px;text-align:left;">
              <thead style="background:#ecfdf5;color:#065f46;">
                <tr>
                  <th style="padding:9px;">ஏஜென்ட் & வங்கி விபரம்</th>
                  <th style="padding:9px;text-align:right;">முந்தைய மாத 50%</th>
                  <th style="padding:9px;text-align:right;">நடப்பு மாத 50%</th>
                  <th style="padding:9px;text-align:right;">மொத்த பட்டுவாடா (₹)</th>
                  <th style="padding:9px;">UTR எண் & உறுதிப்படுத்தல்</th>
                </tr>
              </thead>
              <tbody id="hqAgentPayoutTbody">
                <tr><td colspan="5" style="padding:16px;text-align:center;color:#94a3b8;">மாதத்தைத் தேர்வு செய்து '50/50 கணக்கிடு' அழுத்தவும்</td></tr>
              </tbody>
            </table>
          </div>
        </div>
      `;
      anchor.insertAdjacentElement('afterend', sec);
      window.loadHqAgentHubData();
    }

    window.switchHqAgentTab = function(tabName) {
      ['AGENTS', 'RULES', 'PAYOUT'].forEach(t => {
        const pane = document.getElementById('hqAgPane_' + t);
        const btn = document.getElementById('hqAgTabBtn_' + t);
        if (pane) pane.style.display = (t === tabName) ? 'block' : 'none';
        if (btn) btn.className = 'ag-tab-btn' + (t === tabName ? ' active' : '');
      });
      if (tabName === 'PAYOUT') window.previewHqAgentPayouts();
    };

    window.showHqAgentDoc = function(title, dataUrl) {
      if (!dataUrl) return alert('ஆவணப் படம் பதிவேற்றப்படவில்லை.');
      document.getElementById('hqAgentDocTitle').textContent = title;
      document.getElementById('hqAgentDocImg').src = dataUrl;
      document.getElementById('hqAgentDocPreviewModal').classList.add('open');
    };

    window.loadHqAgentHubData = async function() {
      try {
        const res = await fetch('/api/hq/agents/overview?t=' + Date.now());
        const out = await res.json();
        hqAgentsCache = out.agents || [];
        hqRulesCache = out.rules || [];
        renderHqAgentsTable();
        renderHqAgentRulesTable();
      } catch (e) {}
    };

    function renderHqAgentsTable() {
      const tbody = document.getElementById('hqAgentsListTbody');
      if (!tbody) return;
      if (!hqAgentsCache.length) {
        tbody.innerHTML = '<tr><td colspan="5" style="padding:16px;text-align:center;color:#94a3b8;">ஏஜென்ட் பதிவுகள் இல்லை</td></tr>';
        return;
      }
      tbody.innerHTML = hqAgentsCache.map((a, idx) => {
        const st = a.status || 'PENDING';
        const stBadge = st === 'APPROVED'
          ? `<span class="ag-pill" style="background:#d1fae5;color:#065f46;">✅ APPROVED (L${a.agent_level})</span>`
          : (st === 'REJECTED'
            ? `<span class="ag-pill" style="background:#fee2e2;color:#b91c1c;">❌ REJECTED</span>`
            : `<div style="display:flex;gap:5px;justify-content:center;">
                 <button type="button" onclick="window.decideHqAgent(${a.id}, 'APPROVE')" style="background:#059669;color:#fff;border:none;padding:5px 10px;border-radius:8px;font-size:11px;font-weight:800;cursor:pointer;">✓ Approve</button>
                 <button type="button" onclick="window.decideHqAgent(${a.id}, 'REJECT')" style="background:#dc2626;color:#fff;border:none;padding:5px 9px;border-radius:8px;font-size:11px;font-weight:800;cursor:pointer;">✕</button>
               </div>`);

        return `
          <tr style="border-bottom:1px solid #f1f5f9;">
            <td style="padding:9px;">
              <b style="color:#4c1d95;">${escHtml(a.agent_code)} — ${escHtml(a.full_name)}</b><br>
              📞 ${escHtml(a.mobile)} | ${escHtml(a.level_title)}<br>
              <span style="font-size:11px;color:#64748b;">${escHtml(a.address)}</span>
            </td>
            <td style="padding:9px;font-family:monospace;">
              PAN: <b>${escHtml(a.pan_no)}</b><br>
              ID (${escHtml(a.id_proof_type)}): ${escHtml(a.id_proof_no)}
            </td>
            <td style="padding:9px;font-size:11px;">
              <b>${escHtml(a.bank_name || '-')}</b><br>
              A/c: ${escHtml(a.bank_account_no || '-')}<br>
              IFSC: ${escHtml(a.bank_ifsc || '-')}
            </td>
            <td style="padding:9px;font-size:11px;">
              <b>₹${Number(a.reg_total_paid || 590).toFixed(2)}</b> (UTR: ${escHtml(a.payment_ref_no || '-')})<br>
              <button type="button" onclick="window.viewAgentImgByIndex(${idx}, 'photo')" style="margin-top:4px;background:#ede9fe;color:#5b21b6;border:none;padding:3px 8px;border-radius:6px;font-size:10px;font-weight:800;cursor:pointer;">🖼️ படம்</button>
              <button type="button" onclick="window.viewAgentImgByIndex(${idx}, 'doc')" style="margin-top:4px;background:#fef3c7;color:#92400e;border:none;padding:3px 8px;border-radius:6px;font-size:10px;font-weight:800;cursor:pointer;">📄 ஆவணம்/ரசீது</button>
            </td>
            <td style="padding:9px;text-align:center;">${stBadge}</td>
          </tr>
        `;
      }).join('');
    }

    window.viewAgentImgByIndex = function(idx, kind) {
      const a = hqAgentsCache[idx];
      if (!a) return;
      if (kind === 'photo') window.showHqAgentDoc(`${a.agent_code} — புகைப்படம்`, a.agent_photo);
      else window.showHqAgentDoc(`${a.agent_code} — அடையாளச் சான்று & கட்டண ரசீது`, a.id_proof_photo || a.payment_proof_photo);
    };

    window.decideHqAgent = async function(agentId, action) {
      if (!confirm(action === 'APPROVE' ? '₹590 கட்டணம் சரிபார்க்கப்பட்டு இந்த ஏஜென்ட்டை அங்கீகரிக்கவா?' : 'இந்த ஏஜென்ட் விண்ணப்பத்தை நிராகரிக்கவா?')) return;
      const res = await fetch('/api/hq/agent/decide', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ agent_id: agentId, action: action, admin_id: window.currentUser?.id || 1 })
      });
      const out = await res.json();
      alert(out.message || 'நிறைவேற்றப்பட்டது');
      window.loadHqAgentHubData();
    };

    function renderHqAgentRulesTable() {
      const tbody = document.getElementById('hqAgentRulesTbody');
      if (!tbody) return;
      tbody.innerHTML = hqRulesCache.map(r => `
        <tr style="border-bottom:1px solid #f1f5f9;">
          <td style="padding:8px;"><b>${escHtml(r.product_name)}</b></td>
          <td style="padding:8px;">
            <select id="rl_type_${r.id}" style="border:1px solid #cbd5e1;padding:4px;border-radius:6px;font-size:11px;">
              <option value="PERCENT" ${r.calc_type === 'PERCENT' ? 'selected' : ''}>PERCENT (%)</option>
              <option value="PER_GRAM" ${r.calc_type === 'PER_GRAM' ? 'selected' : ''}>PER_GRAM (₹/g)</option>
              <option value="FLAT" ${r.calc_type === 'FLAT' ? 'selected' : ''}>FLAT (₹)</option>
            </select>
          </td>
          <td style="padding:8px;"><input type="number" step="0.01" id="rl_l1_${r.id}" value="${r.l1_rate}" style="width:65px;border:1px solid #cbd5e1;padding:4px;border-radius:6px;"></td>
          <td style="padding:8px;"><input type="number" step="0.01" id="rl_l2_${r.id}" value="${r.l2_rate}" style="width:65px;border:1px solid #cbd5e1;padding:4px;border-radius:6px;"></td>
          <td style="padding:8px;"><input type="number" step="0.01" id="rl_l3_${r.id}" value="${r.l3_rate}" style="width:65px;border:1px solid #cbd5e1;padding:4px;border-radius:6px;"></td>
          <td style="padding:8px;"><input type="number" step="0.01" id="rl_l4_${r.id}" value="${r.l4_rate}" style="width:65px;border:1px solid #cbd5e1;padding:4px;border-radius:6px;"></td>
          <td style="padding:8px;"><input type="number" step="0.01" id="rl_tm_${r.id}" value="${r.team_override_pct}" style="width:58px;border:1px solid #cbd5e1;padding:4px;border-radius:6px;"></td>
          <td style="padding:8px;"><input type="number" step="0.5" id="rl_bp_${r.id}" value="${r.branch_incentive_points}" style="width:62px;border:1px solid #cbd5e1;padding:4px;border-radius:6px;"></td>
          <td style="padding:8px;"><button type="button" onclick="window.saveHqAgentRule(${r.id})" style="background:#059669;color:#fff;border:none;padding:5px 10px;border-radius:7px;font-size:11px;font-weight:800;cursor:pointer;">💾 சேமி</button></td>
        </tr>
      `).join('');
    }

    window.saveHqAgentRule = async function(ruleId) {
      const payload = {
        id: ruleId,
        calc_type: document.getElementById(`rl_type_${ruleId}`).value,
        l1_rate: document.getElementById(`rl_l1_${ruleId}`).value,
        l2_rate: document.getElementById(`rl_l2_${ruleId}`).value,
        l3_rate: document.getElementById(`rl_l3_${ruleId}`).value,
        l4_rate: document.getElementById(`rl_l4_${ruleId}`).value,
        team_override_pct: document.getElementById(`rl_tm_${ruleId}`).value,
        branch_incentive_points: document.getElementById(`rl_bp_${ruleId}`).value
      };
      const res = await fetch('/api/hq/agent-rules/save', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const out = await res.json();
      alert(out.message || 'சேமிக்கப்பட்டது!');
    };

    window.previewHqAgentPayouts = async function() {
      const ym = document.getElementById('hqAgentPayoutMonth')?.value || new Date().toISOString().slice(0, 7);
      const tbody = document.getElementById('hqAgentPayoutTbody');
      if (!tbody) return;
      tbody.innerHTML = '<tr><td colspan="5" style="padding:16px;text-align:center;">கணக்கிடப்படுகிறது...</td></tr>';

      try {
        const res = await fetch(`/api/hq/agent-payouts/preview?target_month=${encodeURIComponent(ym)}&t=${Date.now()}`);
        const out = await res.json();
        hqPayoutPreviewData = out.data || [];
        if (!hqPayoutPreviewData.length) {
          tbody.innerHTML = '<tr><td colspan="5" style="padding:16px;text-align:center;color:#94a3b8;font-weight:700;">இந்த மாத 5-ம் தேதி பட்டுவாடாவிற்கு நிலுவைத் தொகை ஏதுமில்லை</td></tr>';
          return;
        }
        tbody.innerHTML = hqPayoutPreviewData.map((p, idx) => `
          <tr style="border-bottom:1px solid #f1f5f9;">
            <td style="padding:9px;">
              <b>${escHtml(p.agent_code)} — ${escHtml(p.full_name)}</b> (PAN: ${escHtml(p.pan_no)})<br>
              <span style="font-size:11px;color:#475569;">🏦 ${escHtml(p.bank_name || '-')} | A/c: <b>${escHtml(p.bank_account_no || '-')}</b> | IFSC: ${escHtml(p.bank_ifsc || '-')}</span>
            </td>
            <td style="padding:9px;text-align:right;font-family:monospace;">₹${Number(p.prev_month_half_2).toLocaleString('en-IN', { minimumFractionDigits: 2 })}</td>
            <td style="padding:9px;text-align:right;font-family:monospace;">₹${Number(p.curr_month_half_1).toLocaleString('en-IN', { minimumFractionDigits: 2 })}</td>
            <td style="padding:9px;text-align:right;font-family:monospace;font-weight:900;color:#059669;font-size:13px;">₹${Number(p.total_payout).toLocaleString('en-IN', { minimumFractionDigits: 2 })}</td>
            <td style="padding:9px;">
              <div style="display:flex;gap:6px;">
                <input type="text" id="pay_utr_${idx}" placeholder="வங்கி UTR / Ref No" style="border:1px solid #cbd5e1;padding:5px 8px;border-radius:8px;font-size:11px;width:140px;">
                <button type="button" onclick="window.markHqAgentPayoutPaid(${idx})" style="background:#059669;color:#fff;border:none;padding:5px 10px;border-radius:8px;font-size:11px;font-weight:800;cursor:pointer;">💸 Paid</button>
              </div>
            </td>
          </tr>
        `).join('');
      } catch (e) {}
    };

    window.markHqAgentPayoutPaid = async function(idx) {
      const item = hqPayoutPreviewData[idx];
      if (!item) return;
      const utr = (document.getElementById(`pay_utr_${idx}`)?.value || '').trim();
      if (!utr) return alert('வங்கி பரிவர்த்தனை UTR / Reference எண்ணைக் கட்டாயம் உள்ளிடவும்.');
      if (!confirm(`${item.full_name} (${item.agent_code}) வங்கிக் கணக்கிற்கு ₹${item.total_payout} அனுப்பப்பட்டதை உறுதி செய்யவா?`)) return;

      const res = await fetch('/api/hq/agent-payouts/mark-paid', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          agent_id: item.id,
          curr_month: item.curr_month,
          prev_month: item.prev_month,
          prev_month_half_2: item.prev_month_half_2,
          curr_month_half_1: item.curr_month_half_1,
          utr_ref_no: utr,
          admin_id: window.currentUser?.id || 1
        })
      });
      const out = await res.json();
      alert(res.ok ? out.message : '❌ ' + (out.detail || 'பிழை'));
      if (res.ok) window.previewHqAgentPayouts();
    };

    setInterval(() => {
      injectBranchAgentCounterButton();
      injectHqAgentCommandHub();
    }, 1200);
    setTimeout(() => {
      injectBranchAgentCounterButton();
      injectHqAgentCommandHub();
    }, 600);
  })();

// ===== 👑 DIRECTOR / OWNER CAPITAL & DRAWINGS LEDGER UI MODULE =====
function _isLoginScreenVisible() {
  const signInBtn = Array.from(document.querySelectorAll('button')).find(
    b => /^\s*Sign\s*In\b/i.test(b.innerText || '')
  );
  return Boolean(signInBtn && signInBtn.offsetParent !== null);
}

function _getDirectorActiveUser() {
  if (_isLoginScreenVisible()) return null;
  try {
    if (typeof currentUser !== 'undefined' && currentUser && currentUser.id) return currentUser;
  } catch (e) {}
  if (window.currentUser && window.currentUser.id) return window.currentUser;
  return null;
}

function _getDirectorAccessFlags(user) {
  if (!user || !user.id) return { hasBranch: false, hasHq: false };
  const p = user.permissions || {};
  const rUp = String(user.role_key || '').toUpperCase();
  const isSuper = ['HQ_ADMIN', 'SUPER_ADMIN', 'ADMIN', 'MD', 'CEO'].includes(rUp) || Boolean(p.can_manage_users);
  const hasHq = isSuper || Boolean(p.can_access_director_hq);
  const hasBranch = Boolean(p.can_access_director_branch);
  return { hasBranch, hasHq };
}

// 1. நிர்வாகம் -> பணியாளர் அனுமதிகள் படிவத்தில் 2 செக்பாக்ஸ்களைத் தானாக இணைத்தல்
window._latestStaffDirectory = [];

(function hookStaffPermissionsForDirector() {
  const origFetch = window.fetch;
  window.fetch = async function(input, init) {
    const urlStr = typeof input === 'string' ? input : (input?.url || '');
    const method = String(init?.method || 'GET').toUpperCase();

    // பணியாளர் உருவாக்கம் / திருத்தம் சேமிக்கும்போது 2 செக்பாக்ஸ் மதிப்புகளையும் சேர்த்தல்
    if ((urlStr.includes('/api/admin/staff/create') && method === 'POST') ||
        (/\/api\/admin\/staff\/\d+$/.test(urlStr.split('?')[0]) && method === 'PUT')) {
      try {
        if (init && typeof init.body === 'string') {
          const parsedBody = JSON.parse(init.body);
          const brCb = document.getElementById('perm_can_access_director_branch');
          const hqCb = document.getElementById('perm_can_access_director_hq');
          if (brCb) parsedBody.can_access_director_branch = Boolean(brCb.checked);
          if (hqCb) parsedBody.can_access_director_hq = Boolean(hqCb.checked);
          init = Object.assign({}, init, { body: JSON.stringify(parsedBody) });
        }
      } catch (e) {}
    }

    const response = await origFetch.call(this, input, init);

    // பணியாளர் பட்டியல் லோடு ஆகும்போது நினைவகத்தில் சேமித்தல்
    if (urlStr.includes('/api/admin/staff') && method === 'GET') {
      try {
        response.clone().json().then(d => {
          if (Array.isArray(d?.data)) window._latestStaffDirectory = d.data;
        }).catch(() => {});
      } catch (e) {}
    }
    return response;
  };

  function injectDirectorPermissionCheckboxes() {
    if (document.getElementById('perm_can_access_director_branch')) return;
    const sampleCb = document.querySelector('input[type="checkbox"][id*="can_"]');
    if (!sampleCb) return;

    const itemWrapper = sampleCb.closest('label') || sampleCb.parentElement;
    const gridContainer = itemWrapper ? itemWrapper.parentElement : null;
    if (!gridContainer) return;

    const makeBox = (id, labelText, badgeText) => {
      const lbl = document.createElement('label');
      lbl.className = 'flex items-center gap-2 p-2 rounded-lg border-2 border-amber-400 bg-purple-50 text-xs font-black text-purple-950 cursor-pointer';
      lbl.innerHTML = `
        <input type="checkbox" id="${id}" class="w-4 h-4 accent-purple-800 rounded">
        <span>👑 ${labelText} <span class="text-[10px] font-bold text-purple-700">(${badgeText})</span></span>
      `;
      return lbl;
    };

    gridContainer.appendChild(makeBox('perm_can_access_director_branch', 'Director A/C - Branch', 'கிளை வரவு/பற்று பதிவு'));
    gridContainer.appendChild(makeBox('perm_can_access_director_hq', 'Director A/C - HQ', 'தலைமை பேரேடு & ஒப்புதல்'));
  }

  // பணியாளர் Edit / Reset பொத்தான்களை அழுத்தும்போது செக்பாக்ஸ் நிலையை நிரப்புதல்
  document.addEventListener('click', (ev) => {
    const btn = ev.target.closest('button');
    if (!btn) return;
    const onclickAttr = btn.getAttribute('onclick') || '';
    const m = onclickAttr.match(/editStaff\s*\(\s*(\d+)\s*\)/);
    if (m) {
      const targetId = Number(m[1]);
      setTimeout(() => {
        injectDirectorPermissionCheckboxes();
        const stObj = (window._latestStaffDirectory || []).find(s => Number(s.id) === targetId);
        const brCb = document.getElementById('perm_can_access_director_branch');
        const hqCb = document.getElementById('perm_can_access_director_hq');
        if (brCb) brCb.checked = Boolean(stObj?.can_access_director_branch);
        if (hqCb) hqCb.checked = Boolean(stObj?.can_access_director_hq);
      }, 60);
    } else if (onclickAttr.includes('resetStaff') || onclickAttr.includes('openCreateStaff') || (btn.innerText || '').includes('புதிய பணியாளர்')) {
      setTimeout(() => {
        injectDirectorPermissionCheckboxes();
        const brCb = document.getElementById('perm_can_access_director_branch');
        const hqCb = document.getElementById('perm_can_access_director_hq');
        if (brCb) brCb.checked = false;
        if (hqCb) hqCb.checked = false;
      }, 60);
    }
  }, true);

  setInterval(injectDirectorPermissionCheckboxes, 1500);
})();

// 2. அனுமதி பெற்றவர்களுக்கு மட்டுமே '👑 Director A/C' பொத்தானைக் காட்டுதல்
(function initDirectorLedgerLauncher() {
  function injectDirectorBtn() {
    const user = _getDirectorActiveUser();
    const oldFloatBtn = document.getElementById('btnOpenDirectorLedger');
    if (oldFloatBtn) oldFloatBtn.remove();

    const barBtnExisting = document.getElementById('btnBarDirectorLedger');
    const hqHeaderBtnExisting = document.getElementById('btnHqHeaderDirectorLedger');

    const flags = _getDirectorAccessFlags(user);

    // அனுமதி இல்லையென்றால் அல்லது லாகின் செய்யவில்லையென்றால் பொத்தானை மறைத்தல்
    if (!user || (!flags.hasBranch && !flags.hasHq)) {
      if (barBtnExisting) barBtnExisting.remove();
      if (hqHeaderBtnExisting) hqHeaderBtnExisting.remove();
      return;
    }

    // A. 'Director A/C - Branch' டிக் செய்யப்பட்டவர்களுக்கு கவுண்ட்டர் டூல்பாரில் பொத்தான்
    if (flags.hasBranch && !barBtnExisting) {
      const allBtns = Array.from(document.querySelectorAll('button'));
      const dayCloseBtn = allBtns.find(b => (b.innerText || '').includes('Day Close') && b.offsetParent !== null);
      if (dayCloseBtn && dayCloseBtn.parentElement) {
        const barBtn = document.createElement('button');
        barBtn.id = 'btnBarDirectorLedger';
        barBtn.type = 'button';
        barBtn.onclick = () => openDirectorLedgerModal(flags.hasHq ? 'HQ' : 'BRANCH');
        barBtn.className = 'px-3 py-1.5 rounded-xl text-xs font-black bg-purple-900 hover:bg-purple-800 text-amber-300 border border-amber-400 shadow-sm cursor-pointer transition';
        barBtn.innerHTML = '👑 Director A/C';
        dayCloseBtn.parentElement.appendChild(barBtn);
      }
    } else if (!flags.hasBranch && barBtnExisting) {
      barBtnExisting.remove();
    }

    // B. 'Director A/C - HQ' டிக் செய்யப்பட்டவர்களுக்கு மேல் பட்டையில் Logout அருகே பொத்தான்
    if (flags.hasHq && !hqHeaderBtnExisting) {
      const allBtns = Array.from(document.querySelectorAll('button'));
      const logoutBtn = allBtns.find(b => /^\s*Logout\b/i.test(b.innerText || '') && b.offsetParent !== null);
      if (logoutBtn && logoutBtn.parentElement) {
        const hqBtn = document.createElement('button');
        hqBtn.id = 'btnHqHeaderDirectorLedger';
        hqBtn.type = 'button';
        hqBtn.onclick = () => openDirectorLedgerModal('HQ');
        hqBtn.className = 'px-3 py-1.5 rounded-full text-xs font-black bg-amber-400 hover:bg-amber-300 text-purple-950 shadow cursor-pointer transition';
        hqBtn.innerHTML = '👑 Director A/C';
        logoutBtn.parentElement.insertBefore(hqBtn, logoutBtn);
      }
    } else if (!flags.hasHq && hqHeaderBtnExisting) {
      hqHeaderBtnExisting.remove();
    }
  }
  setInterval(injectDirectorBtn, 1000);
})();

window._directorRowsCache = [];

function openDirectorLedgerModal(forceMode) {
  const user = _getDirectorActiveUser() || {};
  const flags = _getDirectorAccessFlags(user);
  if (!flags.hasBranch && !flags.hasHq) {
    return alert('❌ உங்களுக்கு Director A/C பயன்படுத்தும் அனுமதி இல்லை!');
  }
  const isHqView = (forceMode === 'HQ' && flags.hasHq) || (!flags.hasBranch && flags.hasHq);

  let modal = document.getElementById('directorLedgerModal');
  if (!modal) {
    modal = document.createElement('div');
    modal.id = 'directorLedgerModal';
    modal.className = 'fixed inset-0 bg-slate-900/75 backdrop-blur-sm hidden z-[9998]';
    modal.style.cssText = 'position:fixed;inset:0;padding:16px;align-items:flex-start;justify-content:center;overflow-y:auto;';
    modal.onclick = (e) => {
      if (e.target === modal) modal.classList.add('hidden');
    };
    modal.innerHTML = `
      <div id="directorModalCard" class="bg-white w-full max-w-5xl rounded-2xl shadow-2xl border-2 border-amber-400 overflow-hidden" style="max-height:92vh;display:flex;flex-direction:column;margin:auto;">
        <div class="bg-gradient-to-r from-purple-900 to-purple-800 text-white px-5 py-3.5 flex justify-between items-center" style="flex-shrink:0;">
          <div>
            <h3 id="dirModalTitle" class="font-black text-base text-amber-300">👑 Director A/C — உரிமையாளர் / இயக்குநர் வரவு-பற்று பேரேடு</h3>
            <p id="dirModalSubtitle" class="text-[11px] text-purple-200">கிளை ரொக்க உள்ளீடு/எடுப்பு & நிறுவன வங்கிப் பரிவர்த்தனைகள்</p>
          </div>
          <button type="button" onclick="document.getElementById('directorLedgerModal').classList.add('hidden')" style="background:#dc2626;color:#ffffff;border:none;padding:6px 12px;border-radius:8px;font-weight:900;cursor:pointer;">✕ மூடு</button>
        </div>

        <div class="p-4 space-y-4" style="overflow-y:auto;flex:1;min-height:0;">
          <div id="dirKpiSection" class="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div class="bg-emerald-50 border border-emerald-200 rounded-xl p-3">
              <div class="text-[11px] font-bold text-emerald-700">மொத்த உள்ளீடு (Director Credit / IN)</div>
              <div id="dirKpiIn" class="text-lg font-black text-emerald-900 mt-0.5">₹ 0.00</div>
            </div>
            <div class="bg-rose-50 border border-rose-200 rounded-xl p-3">
              <div class="text-[11px] font-bold text-rose-700">மொத்த சுய எடுப்பு (Director Debit / OUT)</div>
              <div id="dirKpiOut" class="text-lg font-black text-rose-900 mt-0.5">₹ 0.00</div>
            </div>
            <div class="bg-purple-50 border border-purple-200 rounded-xl p-3">
              <div class="text-[11px] font-bold text-purple-700">நிகர உரிமையாளர் இருப்பு (Net Balance)</div>
              <div id="dirKpiNet" class="text-lg font-black text-purple-900 mt-0.5">₹ 0.00</div>
            </div>
          </div>

          <div class="bg-slate-50 border border-slate-200 rounded-xl p-3.5">
            <div class="font-black text-xs text-purple-900 mb-2.5">➕ புதிய Director A/C வரவு / பற்றுப் பதிவு</div>
            <div id="dirFormGrid" class="grid grid-cols-1 sm:grid-cols-4 gap-2.5 text-xs">
              <div>
                <label class="font-bold text-slate-600 block mb-1">இயக்குநர் பெயர் *</label>
                <select id="dir_name" class="w-full border p-2 rounded-lg bg-white font-bold">
                  <option value="Sivaselvan M (MD & CEO)">Sivaselvan M (MD & CEO)</option>
                  <option value="Anuja Paulraj (Director)">Anuja Paulraj (Director)</option>
                </select>
              </div>
              <div>
                <label class="font-bold text-slate-600 block mb-1">பரிவர்த்தனை Type *</label>
                <select id="dir_txn_type" onchange="onDirectorTxnTypeChange()" class="w-full border p-2 rounded-lg bg-white font-bold text-purple-900"></select>
              </div>
              <div id="dir_branch_wrap">
                <label class="font-bold text-slate-600 block mb-1">கிளை *</label>
                <select id="dir_branch_id" class="w-full border p-2 rounded-lg bg-white font-bold"></select>
              </div>
              <div id="dir_bank_wrap" class="hidden">
                <label class="font-bold text-slate-600 block mb-1">நிறுவன வங்கி *</label>
                <select id="dir_bank_id" class="w-full border p-2 rounded-lg bg-white font-bold"></select>
              </div>
              <div>
                <label class="font-bold text-slate-600 block mb-1">தேதி *</label>
                <input type="date" id="dir_txn_date" class="w-full border p-2 rounded-lg bg-white font-bold">
              </div>
              <div>
                <label class="font-bold text-slate-600 block mb-1">தொகை (₹) *</label>
                <input type="number" id="dir_amount" placeholder="0.00" step="0.01" class="w-full border p-2 rounded-lg bg-white font-black text-emerald-800">
              </div>
              <div>
                <label class="font-bold text-slate-600 block mb-1">Ref / UTR எண் (விருப்பம்)</label>
                <input type="text" id="dir_ref_no" placeholder="UTR / Voucher No" class="w-full border p-2 rounded-lg bg-white">
              </div>
              <div class="sm:col-span-2">
                <label class="font-bold text-slate-600 block mb-1">குறிப்புகள் (Remarks)</label>
                <input type="text" id="dir_remarks" placeholder="காரணம் / விவரம்..." class="w-full border p-2 rounded-lg bg-white">
              </div>
            </div>
            <div class="mt-3 flex justify-end">
              <button type="button" id="btnSaveDirectorTxn" onclick="submitDirectorTransaction()" class="bg-purple-900 hover:bg-purple-800 text-amber-300 font-black text-xs px-5 py-2.5 rounded-xl shadow cursor-pointer">
                💾 Director A/C-ல் பதிவிடு
              </button>
            </div>
          </div>

          <div id="dirFilterBar" class="flex flex-wrap items-center justify-between gap-2 bg-white border border-slate-200 rounded-xl p-2.5 text-xs">
            <div class="flex flex-wrap items-center gap-2">
              <select id="dir_filter_status" onchange="loadDirectorTransactions()" class="border p-1.5 rounded-lg font-bold">
                <option value="ALL">அனைத்து நிலைகளும்</option>
                <option value="PENDING">⏳ ஒப்புதல் நிலுவை (PENDING)</option>
                <option value="APPROVED">✅ அங்கீகரிக்கப்பட்டவை (APPROVED)</option>
                <option value="REJECTED">❌ நிராகரிக்கப்பட்டவை</option>
              </select>
              <input type="date" id="dir_filter_from" onchange="loadDirectorTransactions()" class="border p-1.5 rounded-lg">
              <input type="date" id="dir_filter_to" onchange="loadDirectorTransactions()" class="border p-1.5 rounded-lg">
            </div>
            <button type="button" onclick="exportDirectorLedgerCsv()" class="bg-emerald-700 hover:bg-emerald-800 text-white font-bold px-3 py-1.5 rounded-lg cursor-pointer">
              📥 Excel / CSV பதிவிறக்கு
            </button>
          </div>

          <div id="dirLedgerTableWrap" class="overflow-x-auto border border-slate-200 rounded-xl">
            <table class="w-full text-xs text-left">
              <thead class="bg-purple-950 text-amber-300">
                <tr>
                  <th class="p-2.5">தேதி & எண்</th>
                  <th class="p-2.5">இயக்குநர்</th>
                  <th class="p-2.5">வகை</th>
                  <th class="p-2.5">கிளை / வங்கி</th>
                  <th class="p-2.5 text-right">உள்ளீடு (+ IN)</th>
                  <th class="p-2.5 text-right">எடுப்பு (- OUT)</th>
                  <th class="p-2.5">குறிப்பு</th>
                  <th class="p-2.5 text-center">நிலை / செயல்</th>
                </tr>
              </thead>
              <tbody id="directorLedgerTbody" class="divide-y divide-slate-100"></tbody>
            </table>
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(modal);
  }

  window._activeDirectorViewMode = isHqView ? 'HQ' : 'BRANCH';

  const card = document.getElementById('directorModalCard');
  const titleEl = document.getElementById('dirModalTitle');
  const subEl = document.getElementById('dirModalSubtitle');
  const kpiSec = document.getElementById('dirKpiSection');
  const filterBar = document.getElementById('dirFilterBar');
  const tableWrap = document.getElementById('dirLedgerTableWrap');
  const formGrid = document.getElementById('dirFormGrid');

  if (isHqView) {
    if (card) { card.classList.remove('max-w-2xl'); card.classList.add('max-w-5xl'); }
    if (formGrid) { formGrid.classList.remove('sm:grid-cols-2'); formGrid.classList.add('sm:grid-cols-4'); }
    if (titleEl) titleEl.innerText = '👑 Director A/C — HQ உரிமையாளர் வரவு-பற்று பேரேடு';
    if (subEl) subEl.innerText = 'கிளை ரொக்க உள்ளீடு/எடுப்பு & நிறுவன வங்கிப் பரிவர்த்தனைகள் (நாள் ஏடு & வங்கிப் பேரேடு தானியங்கி இணைப்பு)';
    kpiSec?.classList.remove('hidden');
    filterBar?.classList.remove('hidden');
    tableWrap?.classList.remove('hidden');
  } else {
    if (card) { card.classList.remove('max-w-5xl'); card.classList.add('max-w-2xl'); }
    if (formGrid) { formGrid.classList.remove('sm:grid-cols-4'); formGrid.classList.add('sm:grid-cols-2'); }
    if (titleEl) titleEl.innerText = '👑 Director A/C — கிளை வரவு / பற்றுப் பதிவு';
    if (subEl) subEl.innerText = 'பதிவிட்ட பின் தலைமையக ஒப்புதல் (Director A/C - HQ) கிடைத்தவுடன் கிளை நாள் ஏட்டில் இணையும்';
    kpiSec?.classList.add('hidden');
    filterBar?.classList.add('hidden');
    tableWrap?.classList.add('hidden');
  }

  modal.classList.remove('hidden');
  modal.classList.add('flex');
  populateDirectorDropdowns(isHqView);
  if (isHqView) {
    loadDirectorTransactions();
  }
}

function onDirectorTxnTypeChange() {
  const t = document.getElementById('dir_txn_type')?.value || 'OWNER_CASH_IN';
  const isBank = t.includes('BANK');
  document.getElementById('dir_branch_wrap')?.classList.toggle('hidden', isBank);
  document.getElementById('dir_bank_wrap')?.classList.toggle('hidden', !isBank);
}

async function populateDirectorDropdowns(isHqView) {
  const user = _getDirectorActiveUser() || {};
  const activeBrId = user.branch_id || parseInt(document.getElementById('active_branch_id')?.value) || 1;
  const dateEl = document.getElementById('dir_txn_date');
  if (dateEl) {
    dateEl.value = document.getElementById('txn_date')?.value || new Date().toISOString().slice(0, 10);
  }

  const typeSel = document.getElementById('dir_txn_type');
  if (typeSel) {
    typeSel.innerHTML = isHqView
      ? `
        <option value="OWNER_CASH_IN">💵 கிளைக்கு ரொக்கம் உள்ளீடு (+ Cash IN)</option>
        <option value="OWNER_CASH_OUT">💸 கிளையிலிருந்து ரொக்கம் எடுத்தல் (- Cash OUT)</option>
        <option value="OWNER_BANK_IN">🏦 நிறுவன வங்கியில் வரவு (+ Bank IN)</option>
        <option value="OWNER_BANK_OUT">🏧 நிறுவன வங்கியிலிருந்து எடுத்தல் (- Bank OUT)</option>
      `
      : `
        <option value="OWNER_CASH_IN">💵 கிளைக்கு ரொக்கம் உள்ளீடு (+ Cash IN)</option>
        <option value="OWNER_CASH_OUT">💸 கிளையிலிருந்து ரொக்கம் எடுத்தல் (- Cash OUT)</option>
      `;
  }
  onDirectorTxnTypeChange();

  try {
    const reqs = [fetch('/api/admin/branches')];
    if (isHqView) reqs.push(fetch('/api/admin/company-banks'));
    const responses = await Promise.all(reqs);
    const bData = await responses[0].json();
    const bkData = isHqView && responses[1] ? await responses[1].json() : { data: [] };

    const brSel = document.getElementById('dir_branch_id');
    if (brSel) {
      brSel.innerHTML = '';
      (bData.data || []).forEach(b => {
        if (!isHqView && Number(b.id) !== Number(activeBrId)) return;
        const opt = document.createElement('option');
        opt.value = b.id;
        opt.innerText = `${b.branch_name} (${b.branch_code})`;
        brSel.appendChild(opt);
      });
    }

    if (isHqView) {
      const bkSel = document.getElementById('dir_bank_id');
      if (bkSel) {
        bkSel.innerHTML = '';
        (bkData.data || []).forEach(bk => {
          const opt = document.createElement('option');
          opt.value = bk.id;
          opt.innerText = `${bk.bank_name} - ${bk.account_no}`;
          bkSel.appendChild(opt);
        });
      }
    }
  } catch (e) { console.error(e); }
}

async function submitDirectorTransaction() {
  const user = _getDirectorActiveUser() || {};
  const flags = _getDirectorAccessFlags(user);
  const btn = document.getElementById('btnSaveDirectorTxn');
  const activeBrId = parseInt(document.getElementById('dir_branch_id')?.value) || user.branch_id || parseInt(document.getElementById('active_branch_id')?.value) || 1;
  const payload = {
    director_name: document.getElementById('dir_name').value,
    txn_type: document.getElementById('dir_txn_type').value,
    branch_id: activeBrId,
    company_bank_id: flags.hasHq ? (parseInt(document.getElementById('dir_bank_id')?.value) || null) : null,
    txn_date: document.getElementById('dir_txn_date').value,
    amount: parseFloat(document.getElementById('dir_amount').value) || 0,
    reference_no: document.getElementById('dir_ref_no').value.trim(),
    remarks: document.getElementById('dir_remarks').value.trim(),
    staff_id: user.id || 0
  };

  if (payload.amount <= 0) return alert('சரியான தொகையை உள்ளிடவும்.');
  if (btn) { btn.disabled = true; btn.innerText = '⏳ சேமிக்கப்படுகிறது...'; }

  try {
    const res = await fetch('/api/director/transaction/create', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const out = await res.json();
    if (!res.ok) return alert('❌ பிழை: ' + (out.detail || 'சேமிக்க முடியவில்லை'));
    alert(out.message);
    document.getElementById('dir_amount').value = '';
    document.getElementById('dir_ref_no').value = '';
    document.getElementById('dir_remarks').value = '';

    if (window._activeDirectorViewMode === 'HQ') {
      loadDirectorTransactions();
      _refreshDirectorPendingBadge();
    } else {
      document.getElementById('directorLedgerModal')?.classList.add('hidden');
    }
  } catch (e) {
    alert('❌ இணைப்புப் பிழை: ' + e.message);
  } finally {
    if (btn) { btn.disabled = false; btn.innerText = '💾 Director A/C-ல் பதிவிடு'; }
  }
}

window._directorCurrentPage = 1;
window._directorPageSize = 10;

async function loadDirectorTransactions() {
  const user = _getDirectorActiveUser() || {};
  const flags = _getDirectorAccessFlags(user);
  if (!flags.hasHq) return;

  const st = document.getElementById('dir_filter_status')?.value || 'ALL';
  const fDt = document.getElementById('dir_filter_from')?.value || '';
  const tDt = document.getElementById('dir_filter_to')?.value || '';

  const res = await fetch(`/api/director/transactions?branch_id=0&status=${st}&from_date=${fDt}&to_date=${tDt}&staff_id=${user.id}&t=${Date.now()}`);
  const out = await res.json();
  if (!res.ok) return alert('❌ பிழை: ' + (out.detail || 'தரவு பெற முடியவில்லை'));

  window._directorRowsCache = out.data || [];
  window._directorCurrentPage = 1;

  const s = out.summary || {};
  document.getElementById('dirKpiIn').innerText = `₹ ${Number(s.total_invested || 0).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
  document.getElementById('dirKpiOut').innerText = `₹ ${Number(s.total_withdrawn || 0).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
  document.getElementById('dirKpiNet').innerText = `₹ ${Number(s.net_balance || 0).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;

  renderDirectorLedgerPage(1);
}

function renderDirectorLedgerPage(page) {
  const rows = window._directorRowsCache || [];
  const pageSize = window._directorPageSize || 10;
  const totalPages = Math.max(1, Math.ceil(rows.length / pageSize));
  const safePage = Math.min(Math.max(1, page), totalPages);
  window._directorCurrentPage = safePage;

  const typeLabels = {
    OWNER_CASH_IN: '💵 கிளை ரொக்க உள்ளீடு',
    OWNER_CASH_OUT: '💸 கிளை ரொக்க எடுப்பு',
    OWNER_BANK_IN: '🏦 வங்கி வரவு',
    OWNER_BANK_OUT: '🏧 வங்கி எடுப்பு'
  };

  const tbody = document.getElementById('directorLedgerTbody');
  if (!tbody) return;
  tbody.innerHTML = '';

  let pager = document.getElementById('directorPaginationBar');
  const tableWrap = document.getElementById('dirLedgerTableWrap');
  if (!pager && tableWrap && tableWrap.parentElement) {
    pager = document.createElement('div');
    pager.id = 'directorPaginationBar';
    pager.style.cssText = 'display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;padding:10px 4px 2px 4px;font-size:12px;';
    tableWrap.insertAdjacentElement('afterend', pager);
  }

  if (!rows.length) {
    tbody.innerHTML = '<tr><td colspan="8" class="p-4 text-center text-slate-400">பதிவுகள் எதுவும் இல்லை.</td></tr>';
    if (pager) pager.innerHTML = '';
    return;
  }

  const startIdx = (safePage - 1) * pageSize;
  const pageRows = rows.slice(startIdx, startIdx + pageSize);

  pageRows.forEach(r => {
    const isIn = r.txn_type === 'OWNER_CASH_IN' || r.txn_type === 'OWNER_BANK_IN';
    const amtStr = `₹ ${Number(r.amount || 0).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
    const place = r.txn_type.includes('BANK') ? r.bank_label : r.branch_name;

    let actionHtml = r.status === 'APPROVED'
      ? `<span style="background:#dcfce7;color:#166534;padding:2px 8px;border-radius:6px;font-weight:800;font-size:10px;">APPROVED</span>`
      : `<span style="background:#fee2e2;color:#991b1b;padding:2px 8px;border-radius:6px;font-weight:800;font-size:10px;">${r.status}</span>`;

    if (r.status === 'PENDING') {
      actionHtml = `
        <button type="button" onclick="decideDirectorTxn(${r.id}, 'APPROVE')" style="background-color:#059669;color:#ffffff;border:none;padding:4px 9px;border-radius:6px;font-weight:800;font-size:11px;margin-right:4px;cursor:pointer;box-shadow:0 1px 3px rgba(0,0,0,0.2);">✔ Approve</button>
        <button type="button" onclick="decideDirectorTxn(${r.id}, 'REJECT')" style="background-color:#dc2626;color:#ffffff;border:none;padding:4px 9px;border-radius:6px;font-weight:800;font-size:11px;cursor:pointer;box-shadow:0 1px 3px rgba(0,0,0,0.2);">✕ Reject</button>
      `;
    }

    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td class="p-2.5"><div class="font-bold">${r.txn_date}</div><div class="font-mono text-[10px] text-slate-500">${r.txn_no}</div></td>
      <td class="p-2.5 font-bold text-purple-900">${r.director_name}</td>
      <td class="p-2.5 font-bold">${typeLabels[r.txn_type] || r.txn_type}</td>
      <td class="p-2.5">${place}</td>
      <td class="p-2.5 text-right font-black text-emerald-700">${isIn ? amtStr : '-'}</td>
      <td class="p-2.5 text-right font-black text-rose-700">${!isIn ? amtStr : '-'}</td>
      <td class="p-2.5 text-slate-600">${r.remarks || r.reference_no || '-'}</td>
      <td class="p-2.5 text-center whitespace-nowrap">${actionHtml}</td>
    `;
    tbody.appendChild(tr);
  });

  if (pager) {
    const endIdx = Math.min(startIdx + pageSize, rows.length);
    const prevDisabled = safePage <= 1;
    const nextDisabled = safePage >= totalPages;
    pager.innerHTML = `
      <div style="color:#475569;font-weight:700;">
        காண்பிப்பது: <b>${startIdx + 1} – ${endIdx}</b> / மொத்தம் <b>${rows.length}</b> பதிவுகள் (பக்கம் ${safePage} / ${totalPages})
      </div>
      <div style="display:flex;gap:8px;">
        <button type="button" ${prevDisabled ? 'disabled' : ''} onclick="renderDirectorLedgerPage(${safePage - 1})"
          style="padding:5px 12px;border-radius:8px;font-weight:800;border:1px solid #cbd5e1;background:${prevDisabled ? '#f1f5f9' : '#723a91'};color:${prevDisabled ? '#94a3b8' : '#ffffff'};cursor:${prevDisabled ? 'not-allowed' : 'pointer'};">
          ⬅️ முந்தைய 10
        </button>
        <button type="button" ${nextDisabled ? 'disabled' : ''} onclick="renderDirectorLedgerPage(${safePage + 1})"
          style="padding:5px 12px;border-radius:8px;font-weight:800;border:1px solid #cbd5e1;background:${nextDisabled ? '#f1f5f9' : '#723a91'};color:${nextDisabled ? '#94a3b8' : '#ffffff'};cursor:${nextDisabled ? 'not-allowed' : 'pointer'};">
          அடுத்த 10 ➡️
        </button>
      </div>
    `;
  }
}

async function decideDirectorTxn(id, action) {
  if (!confirm(`இந்த Director A/C பதிவை ${action === 'APPROVE' ? 'அங்கீகரிக்கவா?' : 'நிராகரிக்கவா?'}`)) return;
  const user = _getDirectorActiveUser() || {};
  const res = await fetch(`/api/director/transaction/${id}/decide`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action, admin_id: user.id || 0 })
  });
  const out = await res.json();
  if (!res.ok) return alert('❌ பிழை: ' + (out.detail || 'தோல்வி'));
  alert(out.message);
  loadDirectorTransactions();
  _refreshDirectorPendingBadge();
}

function exportDirectorLedgerCsv() {
  const rows = window._directorRowsCache || [];
  if (!rows.length) return alert('பதிவிறக்கத் தரவுகள் இல்லை.');
  const headers = ['Date', 'Txn_No', 'Director', 'Type', 'Branch_or_Bank', 'Cash_Bank_IN', 'Cash_Bank_OUT', 'Status', 'Remarks'];
  const csvLines = [headers.join(',')];
  rows.forEach(r => {
    const isIn = r.txn_type === 'OWNER_CASH_IN' || r.txn_type === 'OWNER_BANK_IN';
    const place = (r.txn_type.includes('BANK') ? r.bank_label : r.branch_name).replace(/,/g, ' ');
    const rem = (r.remarks || r.reference_no || '').replace(/,/g, ' ');
    csvLines.push([
      r.txn_date, r.txn_no, `"${r.director_name}"`, r.txn_type, `"${place}"`,
      isIn ? r.amount : 0, !isIn ? r.amount : 0, r.status, `"${rem}"`
    ].join(','));
  });
  const blob = new Blob(['\uFEFF' + csvLines.join('\n')], { type: 'text/csv;charset=utf-8;' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `Director_AC_Ledger_${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
}

async function _refreshDirectorPendingBadge() {
  const user = _getDirectorActiveUser();
  const flags = _getDirectorAccessFlags(user);
  if (!user || !flags.hasHq) return;
  try {
    const res = await fetch(`/api/director/transactions?status=PENDING&staff_id=${user.id}&t=${Date.now()}`);
    const out = await res.json();
    const pCnt = Number(out?.summary?.pending_count || (out?.data || []).length || 0);
    const badgeHtml = pCnt > 0
      ? ` <span style="background:#dc2626;color:#fff;padding:1px 7px;border-radius:999px;font-size:11px;margin-left:4px;font-weight:900;">${pCnt}</span>`
      : '';
    const hqBtn = document.getElementById('btnHqHeaderDirectorLedger');
    if (hqBtn) hqBtn.innerHTML = '👑 Director A/C' + badgeHtml;
  } catch (e) {}
}
setTimeout(_refreshDirectorPendingBadge, 2500);
setInterval(_refreshDirectorPendingBadge, 20000);

// ===== 🪪 KYC RELATION DROPDOWN (S/O, D/O, W/O, C/O) ENHANCEMENT =====
(function enhanceKycRelationSelect() {
  function upgradeSelect() {
    const selects = Array.from(document.querySelectorAll('select'));
    for (const sel of selects) {
      if (sel.dataset.mgRelationUpgraded === '1') continue;
      if (/nominee/i.test((sel.id || '') + ' ' + (sel.name || ''))) continue;

      const optTexts = Array.from(sel.options).map(o => (o.value + ' ' + o.text).toLowerCase()).join(' ');
      if (optTexts.includes('father') || optTexts.includes('husband') || optTexts.includes('தந்தை')) {
        const prevVal = String(sel.value || '').trim().toUpperCase();
        sel.innerHTML = `
          <option value="S/O">S/O (மகன் / தந்தை பெயர்)</option>
          <option value="D/O">D/O (மகள் / தந்தை பெயர்)</option>
          <option value="W/O">W/O (மனைவி / கணவர் பெயர்)</option>
          <option value="C/O">C/O (பாதுகாவலர் / தாய் பெயர்)</option>
        `;
        if (prevVal === 'HUSBAND' || prevVal === 'W/O') sel.value = 'W/O';
        else if (prevVal === 'DAUGHTER' || prevVal === 'D/O') sel.value = 'D/O';
        else if (prevVal === 'MOTHER' || prevVal === 'C/O') sel.value = 'C/O';
        else sel.value = 'S/O';

        sel.dataset.mgRelationUpgraded = '1';
      }
    }
  }
  setInterval(upgradeSelect, 1000);
})();

// ===== 🖼️ AUTO IMAGE COMPRESSOR (MAX 1024px & <= 150 KB) & LAZY PACKET PHOTO VIEWER =====
window.compressImageMax150KB = function(file, maxDim = 1024, maxBytes = 150 * 1024) {
  return new Promise((resolve) => {
    if (!file || !file.type || !file.type.startsWith('image/')) {
      return resolve(file);
    }
    if (file.size <= maxBytes) {
      return resolve(file);
    }

    const reader = new FileReader();
    reader.onload = function(ev) {
      const img = new Image();
      img.onload = function() {
        let w = img.width;
        let h = img.height;
        if (w > maxDim || h > maxDim) {
          if (w >= h) {
            h = Math.round((h * maxDim) / w);
            w = maxDim;
          } else {
            w = Math.round((w * maxDim) / h);
            h = maxDim;
          }
        }

        const canvas = document.createElement('canvas');
        canvas.width = w;
        canvas.height = h;
        const ctx = canvas.getContext('2d');
        ctx.fillStyle = '#ffffff';
        ctx.fillRect(0, 0, w, h);
        ctx.drawImage(img, 0, 0, w, h);

        const qualities = [0.82, 0.72, 0.62, 0.52, 0.42, 0.32, 0.25];
        let stepIdx = 0;

        function tryNextQuality() {
          const q = qualities[stepIdx] || 0.25;
          canvas.toBlob((blob) => {
            if (!blob) return resolve(file);
            if (blob.size <= maxBytes || stepIdx >= qualities.length - 1) {
              const outName = (file.name || 'photo.jpg').replace(/\.[^.]+$/, '') + '.jpg';
              const compressedFile = new File([blob], outName, {
                type: 'image/jpeg',
                lastModified: Date.now()
              });
              resolve(compressedFile);
            } else {
              stepIdx++;
              tryNextQuality();
            }
          }, 'image/jpeg', q);
        }

        tryNextQuality();
      };
      img.onerror = () => resolve(file);
      img.src = ev.target.result;
    };
    reader.onerror = () => resolve(file);
    reader.readAsDataURL(file);
  });
};

// Token Photo, Receipt Photo உட்பட அனைத்து <input type="file"> படங்களையும் தானாக 150 KB-க்குள் சுருக்குதல்
(function attachGlobalImageCompressionInterceptor() {
  document.addEventListener('change', async function(e) {
    if (!e.isTrusted) return;
    const input = e.target;
    if (!input || input.tagName !== 'INPUT' || input.type !== 'file') return;
    if (!input.files || input.files.length === 0) return;

    const origFiles = Array.from(input.files);
    const needsCompress = origFiles.some(f => f.type && f.type.startsWith('image/') && f.size > 150 * 1024);
    if (!needsCompress) return;

    e.stopImmediatePropagation();
    try {
      const dt = new DataTransfer();
      for (const f of origFiles) {
        if (f.type && f.type.startsWith('image/') && f.size > 150 * 1024) {
          const smallFile = await window.compressImageMax150KB(f, 1024, 150 * 1024);
          dt.items.add(smallFile);
        } else {
          dt.items.add(f);
        }
      }
      input.files = dt.files;
    } catch (err) {
      console.warn('Image compress fallback:', err);
    }
    input.dispatchEvent(new Event('change', { bubbles: true }));
  }, true);
})();

// குறிப்பிட்ட ஒரு பாக்கெட்டின் Token / Receipt படத்தை மட்டும் Lazy-Load செய்து காட்டும் சாளரம்
window.viewPacketPhotoLazy = async function(packetId, photoType = 'TOKEN', loanNo = '') {
  let modal = document.getElementById('lazyPacketPhotoModal');
  if (!modal) {
    modal = document.createElement('div');
    modal.id = 'lazyPacketPhotoModal';
    modal.className = 'fixed inset-0 bg-slate-900/80 backdrop-blur-sm hidden items-center justify-center z-[9999] p-4';
    modal.innerHTML = `
      <div class="bg-white w-full max-w-2xl rounded-2xl shadow-2xl border-2 border-purple-700 overflow-hidden">
        <div class="bg-purple-900 text-white px-4 py-3 flex justify-between items-center">
          <h4 id="lazyPktPhotoTitle" class="font-black text-sm text-amber-300">📸 பாக்கெட் ஆவணப் படம்</h4>
          <button type="button" onclick="document.getElementById('lazyPacketPhotoModal').classList.add('hidden')" class="bg-white/20 hover:bg-white/30 px-2.5 py-1 rounded-lg font-bold cursor-pointer">✕</button>
        </div>
        <div id="lazyPktPhotoBody" class="p-4 text-center max-h-[80vh] overflow-y-auto bg-slate-50"></div>
      </div>
    `;
    document.body.appendChild(modal);
  }

  const titleEl = document.getElementById('lazyPktPhotoTitle');
  const bodyEl = document.getElementById('lazyPktPhotoBody');
  const isRedeem = String(photoType || '').toUpperCase().includes('REDEEM');
  titleEl.innerText = isRedeem
    ? `📄 வங்கி மீட்பு ரசீதுப் படம் (Redeem Receipt) — ${loanNo || '#' + packetId}`
    : `🎟️ வங்கி லாக்கர் டோக்கன் படம் (Token Photo) — ${loanNo || '#' + packetId}`;

  bodyEl.innerHTML = '<div class="py-10 font-bold text-purple-800">⏳ படம் பதிவிறக்கப்படுகிறது...</div>';
  modal.classList.remove('hidden');
  modal.classList.add('flex');

  try {
    const pid = Number(packetId) || 0;
    const res = await fetch(`/api/hq/packets/${pid}/photos?loan_no=${encodeURIComponent(loanNo || '')}&t=${Date.now()}`);
    const out = await res.json();
    if (!res.ok) throw new Error(out.detail || 'படம் கிடைக்கவில்லை');

    const d = out.data || {};
    const imgSrc = isRedeem
      ? (d.bank_redeem_receipt_photo || d.bank_token_photo)
      : (d.bank_token_photo || d.bank_redeem_receipt_photo);

    if (!imgSrc) {
      bodyEl.innerHTML = '<div class="py-8 text-rose-600 font-bold">இந்தப் பாக்கெட்டிற்குப் படம் பதிவேற்றப்படவில்லை.</div>';
      return;
    }

    bodyEl.innerHTML = `
      <div class="text-xs text-slate-600 font-bold mb-2">
        கடன் எண்: <span class="text-purple-900">${d.loan_no || '-'}</span> |
        வங்கி: <span class="text-purple-900">${d.bank_name || '-'}</span> |
        லாக்கர்: <span class="text-purple-900">${d.bank_locker_name || '-'}</span>
      </div>
      <img src="${imgSrc}" alt="Packet Document" class="max-w-full max-h-[65vh] mx-auto rounded-xl border border-slate-300 shadow" />
    `;
  } catch (err) {
    bodyEl.innerHTML = `<div class="py-8 text-rose-600 font-bold">❌ பிழை: ${err.message}</div>`;
  }
};

// ===== ⏱️ GLOBAL AUTO-REFRESH THROTTLE (ALL 4s-29s POLLERS -> 30s) =====
(function enforce30SecAutoRefresh() {
  if (window._mgIntervalThrottled) return;
  window._mgIntervalThrottled = true;
  const _origSetInterval = window.setInterval;
  window.setInterval = function(fn, delay, ...args) {
    const ms = Number(delay);
    if (!isNaN(ms) && ms >= 4000 && ms < 30000) {
      const wrappedFn = typeof fn === 'function'
        ? function() {
            if (document.hidden) return;
            return fn.apply(this, arguments);
          }
        : fn;
      return _origSetInterval.call(window, wrappedFn, 30000, ...args);
    }
    return _origSetInterval.call(window, fn, delay, ...args);
  };
})();

// ===== 📊 ADMIN-ONLY "Accounts" MENU BUTTON & STRICT LOGOUT GUARD =====
(function initAdminOnlyAccountsButton() {
  if (window._mgAdminAccountsBtnInit) return;
  window._mgAdminAccountsBtnInit = true;

  function clearAccountsSessionStorage() {
    try {
      sessionStorage.removeItem('mg_accounts_user');
      localStorage.removeItem('mg_accounts_user');
      localStorage.setItem('mg_force_logout_ts', String(Date.now()));
    } catch (e) {}
  }

  function isStrictAdmin(u) {
    if (!u || typeof u !== 'object') return false;
    const role = String(u.role_key || '').trim().toUpperCase();
    const perms = u.permissions || {};
    return (
      ['HQ_ADMIN', 'ADMIN', 'SUPER_ADMIN', 'MD', 'CEO'].includes(role) ||
      u.can_manage_users === true ||
      perms.can_manage_users === true
    );
  }

  function getActiveStaffUser() {
    if (typeof currentUser !== 'undefined' && currentUser && (currentUser.id || currentUser.username)) {
      return currentUser;
    }
    if (window.currentUser && (window.currentUser.id || window.currentUser.username)) {
      return window.currentUser;
    }
    const keys = ['currentUser', 'mg_user', 'gold_user', 'staff_user', 'user'];
    for (const k of keys) {
      try {
        const raw = localStorage.getItem(k) || sessionStorage.getItem(k);
        if (raw) {
          const obj = JSON.parse(raw);
          if (obj && (obj.id || obj.username)) return obj;
        }
      } catch (e) {}
    }
    return null;
  }

  // Logout பொத்தான் கிளிக் செய்த உடனே Accounts அனுமதியை அழித்தல்
  document.addEventListener('click', function(e) {
    const target = e.target && e.target.closest('button, a');
    if (!target) return;
    const txt = (target.innerText || '').trim();
    if (/logout|வெளியேறு/i.test(txt)) {
      clearAccountsSessionStorage();
    }
  }, true);

  function syncAccountsButtonVisibility() {
    const passInp = document.querySelector('input[type="password"]');
    const isLoginVisible = Boolean(passInp && passInp.offsetParent !== null);
    const u = isLoginVisible ? null : getActiveStaffUser();
    const allowed = isStrictAdmin(u);
    let btn = document.getElementById('mgAdminAccountsNavBtn');

    if (!allowed) {
      if (btn) btn.remove();
      clearAccountsSessionStorage();
      return;
    }

    const rmsBtn = Array.from(document.querySelectorAll('a, button')).find(el => {
      if (el.offsetParent === null) return false;
      const href = (el.getAttribute('href') || '').trim();
      const txt = (el.innerText || '').trim();
      return href.includes('/rms') || txt === 'RMS' || txt.endsWith(' RMS');
    });

    if (!btn) {
      btn = document.createElement('button');
      btn.id = 'mgAdminAccountsNavBtn';
      btn.type = 'button';
      btn.innerHTML = '📊 Accounts';
      btn.title = 'Admin Only: Trading, P&L & Balance Sheet';
      btn.className = 'px-3 py-1.5 rounded-lg text-xs font-extrabold transition cursor-pointer whitespace-nowrap';
      btn.style.cssText = 'background:linear-gradient(135deg,#facc15,#d4af37);color:#3b0764;border:1px solid #fef08a;box-shadow:0 2px 6px rgba(0,0,0,0.2);';
      btn.onclick = function() {
        const latestU = getActiveStaffUser();
        if (!isStrictAdmin(latestU)) {
          clearAccountsSessionStorage();
          alert('⛔ அட்மின் (HQ Admin) மட்டுமே இந்தப் பக்கத்தைப் பார்க்க முடியும்!');
          return;
        }
        const sessionPayload = Object.assign({}, latestU, { _acc_ts: Date.now() });
        try {
          sessionStorage.setItem('mg_accounts_user', JSON.stringify(sessionPayload));
          localStorage.setItem('mg_accounts_user', JSON.stringify(sessionPayload));
        } catch (e) {}
        window.location.href = '/accounts';
      };
    }

    if (rmsBtn && rmsBtn.parentElement) {
      if (rmsBtn.nextElementSibling !== btn) {
        rmsBtn.insertAdjacentElement('afterend', btn);
      }
    } else if (!btn.parentElement) {
      const headerBar = document.querySelector('header');
      if (headerBar) headerBar.appendChild(btn);
    }
  }

  setInterval(syncAccountsButtonVisibility, 2000);
  setTimeout(syncAccountsButtonVisibility, 400);
})();

// ===== 🎯 SALES HUB MENU BUTTON (ADMIN + PERMITTED SALES USERS ONLY) =====
(function initSalesHubMenuButton() {
  if (window._mgSalesMenuBtnInit) return;
  window._mgSalesMenuBtnInit = true;

  let _cachedAccessUserId = 0;
  let _cachedAccessAllowed = false;
  let _checkingInFlight = false;

  function clearSalesStorage() {
    try {
      sessionStorage.removeItem('mg_sales_user');
      localStorage.removeItem('mg_sales_user');
    } catch (e) {}
  }

  function getLoggedStaffObj() {
    if (typeof currentUser !== 'undefined' && currentUser && currentUser.id) return currentUser;
    if (window.currentUser && window.currentUser.id) return window.currentUser;
    const keys = ['currentUser', 'mg_user', 'gold_user', 'staff_user', 'user'];
    for (const k of keys) {
      try {
        const raw = localStorage.getItem(k) || sessionStorage.getItem(k);
        if (raw) {
          const obj = JSON.parse(raw);
          if (obj && obj.id) return obj;
        }
      } catch (e) {}
    }
    return null;
  }

  function hasImmediateSalesRole(u) {
    if (!u) return false;
    const role = String(u.role_key || '').trim().toUpperCase();
    return (
      ['HQ_ADMIN', 'ADMIN', 'SUPER_ADMIN', 'MD', 'CEO', 'SALES_HEAD'].includes(role) ||
      u.can_manage_users === true ||
      u.can_access_sales_hub === true
    );
  }

  document.addEventListener('click', function(e) {
    const target = e.target && e.target.closest('button, a');
    if (!target) return;
    if (/logout|வெளியேறு/i.test((target.innerText || '').trim())) {
      _cachedAccessUserId = 0;
      _cachedAccessAllowed = false;
      clearSalesStorage();
    }
  }, true);

  async function verifyAndRenderSalesButton() {
    const passInp = document.querySelector('input[type="password"]');
    const isLoginScreen = Boolean(passInp && passInp.offsetParent !== null);
    const u = isLoginScreen ? null : getLoggedStaffObj();
    let btn = document.getElementById('mgSalesHubNavBtn');

    if (!u || !u.id) {
      _cachedAccessUserId = 0;
      _cachedAccessAllowed = false;
      if (btn) btn.remove();
      clearSalesStorage();
      return;
    }

    let allowed = hasImmediateSalesRole(u);
    if (!allowed) {
      if (_cachedAccessUserId === Number(u.id)) {
        allowed = _cachedAccessAllowed;
      } else if (!_checkingInFlight) {
        _checkingInFlight = true;
        try {
          const res = await fetch(`/api/sales/my-access?staff_id=${u.id}&t=${Date.now()}`);
          const out = await res.json();
          _cachedAccessUserId = Number(u.id);
          _cachedAccessAllowed = Boolean(out?.access?.allowed);
          allowed = _cachedAccessAllowed;
        } catch (e) {}
        _checkingInFlight = false;
      }
    }

    if (!allowed) {
      if (btn) btn.remove();
      clearSalesStorage();
      return;
    }

    const anchorBtn =
      document.getElementById('mgAdminAccountsNavBtn') ||
      Array.from(document.querySelectorAll('a, button')).find(el => {
        if (el.offsetParent === null) return false;
        const href = (el.getAttribute('href') || '').trim();
        const txt = (el.innerText || '').trim();
        return href.includes('/rms') || txt === 'RMS' || txt.endsWith(' RMS');
      });

    if (!btn) {
      btn = document.createElement('button');
      btn.id = 'mgSalesHubNavBtn';
      btn.type = 'button';
      btn.innerHTML = '🎯 Sales';
      btn.title = 'Sales Targets & Branch Performance';
      btn.className = 'px-3 py-1.5 rounded-lg text-xs font-extrabold transition cursor-pointer whitespace-nowrap';
      btn.style.cssText = 'background:linear-gradient(135deg,#10b981,#059669);color:#ffffff;border:1px solid #6ee7b7;box-shadow:0 2px 6px rgba(0,0,0,0.2);margin-left:4px;';
      btn.onclick = function() {
        const latestU = getLoggedStaffObj();
        if (!latestU || !latestU.id) return;
        const payload = Object.assign({}, latestU, { _sales_ts: Date.now() });
        try {
          sessionStorage.setItem('mg_sales_user', JSON.stringify(payload));
          localStorage.setItem('mg_sales_user', JSON.stringify(payload));
        } catch (e) {}
        window.location.href = '/sales';
      };
    }

    if (anchorBtn && anchorBtn.parentElement) {
      if (anchorBtn.nextElementSibling !== btn) {
        anchorBtn.insertAdjacentElement('afterend', btn);
      }
    } else if (!btn.parentElement) {
      const headerBar = document.querySelector('header');
      if (headerBar) headerBar.appendChild(btn);
    }
  }

  setInterval(verifyAndRenderSalesButton, 2500);
  setTimeout(verifyAndRenderSalesButton, 700);
})();

// ===== 🔗 ON-DEMAND AUDIT DOCUMENT VIEWER (LINK-BASED) & AUTO-COMPRESSOR =====
(function initOnDemandAuditDocViewer() {
  if (window._mgOnDemandAuditDocInit) return;
  window._mgOnDemandAuditDocInit = true;

  // 1. லிங்க் மூலம் குறிப்பிட்ட 1 ஆவணத்தை மட்டும் திறக்கும் பாப்-அப் சாரளம்
  window.openAuditDocByLink = async function(apiLink, fallbackTitle = 'ஆவணம்') {
    if (!apiLink) {
      alert('⚠️ இந்தப் பதிவிற்கு ஆவணம் இணைக்கப்படவில்லை.');
      return;
    }

    let modal = document.getElementById('mgAuditOnDemandModal');
    if (!modal) {
      modal = document.createElement('div');
      modal.id = 'mgAuditOnDemandModal';
      modal.style.cssText = 'position:fixed;inset:0;background:rgba(15,23,42,0.82);z-index:99999;display:flex;align-items:center;justify-content:center;padding:16px;';
      modal.innerHTML = `
        <div style="background:#fff;border-radius:18px;max-width:860px;width:100%;max-height:92vh;display:flex;flex-direction:column;overflow:hidden;box-shadow:0 20px 50px rgba(0,0,0,0.45);">
          <div style="background:linear-gradient(135deg,#3b0764,#6b21a8);color:#fde047;padding:12px 18px;display:flex;justify-content:space-between;align-items:center;gap:10px;">
            <span id="mgAuditModalTitle" style="font-weight:900;font-size:14px;">📄 ஆவணம்</span>
            <div style="display:flex;gap:8px;align-items:center;">
              <a id="mgAuditModalDownload" href="#" download="Audit_Document" style="background:#10b981;color:#fff;padding:5px 12px;border-radius:8px;font-size:12px;font-weight:800;text-decoration:none;">⬇️ பதிவிறக்கு</a>
              <button type="button" onclick="document.getElementById('mgAuditOnDemandModal').style.display='none';document.getElementById('mgAuditModalBody').innerHTML='';" style="background:#e11d48;color:#fff;border:none;padding:5px 12px;border-radius:8px;font-size:12px;font-weight:900;cursor:pointer;">✕ மூடு</button>
            </div>
          </div>
          <div id="mgAuditModalBody" style="padding:18px;overflow:auto;text-align:center;background:#f8fafc;min-height:260px;display:flex;align-items:center;justify-content:center;"></div>
        </div>
      `;
      document.body.appendChild(modal);
    }

    const titleEl = document.getElementById('mgAuditModalTitle');
    const bodyEl = document.getElementById('mgAuditModalBody');
    const dlEl = document.getElementById('mgAuditModalDownload');

    titleEl.innerText = '⏳ ' + fallbackTitle + ' ஏற்றப்படுகிறது...';
    bodyEl.innerHTML = '<div style="font-weight:800;color:#581c87;font-size:13px;">⏳ சர்வரிலிருந்து இந்த ஆவணம் மட்டும் எடுக்கப்படுகிறது...</div>';
    dlEl.style.display = 'none';
    modal.style.display = 'flex';

    try {
      const sep = apiLink.includes('?') ? '&' : '?';
      const res = await fetch(`${apiLink}${sep}t=${Date.now()}`);
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'ஆவணம் கிடைக்கவில்லை');

      const fileUrl = data.file_url || '';
      titleEl.innerText = '📄 ' + (data.title || fallbackTitle);

      if (fileUrl.startsWith('data:application/pdf') || fileUrl.toLowerCase().endsWith('.pdf')) {
        bodyEl.innerHTML = `<iframe src="${fileUrl}" style="width:100%;height:72vh;border:none;border-radius:10px;"></iframe>`;
      } else {
        bodyEl.innerHTML = `<img src="${fileUrl}" alt="Audit Doc" style="max-width:100%;max-height:74vh;border-radius:10px;box-shadow:0 4px 16px rgba(0,0,0,0.15);" />`;
      }

      dlEl.href = fileUrl;
      dlEl.style.display = 'inline-block';
    } catch (err) {
      bodyEl.innerHTML = `<div style="color:#dc2626;font-weight:800;font-size:13px;">❌ ${err.message}</div>`;
    }
  };

  // 2. பதிவேற்றும் படங்களை 150 KB-க்குள் சுருக்கும் பொது உதவி ஃபங்ஷன்
  window.compressAuditImageTo150KB = function(file) {
    return new Promise((resolve, reject) => {
      if (!file) return resolve(null);
      if (file.type === 'application/pdf') {
        if (file.size > 1.4 * 1024 * 1024) {
          return reject(new Error('PDF கோப்பு 1.4 MB-க்கு குறைவாக இருக்க வேண்டும்.'));
        }
        const r = new FileReader();
        r.onload = () => resolve(r.result);
        r.onerror = () => reject(new Error('PDF படிப்பதில் பிழை'));
        r.readAsDataURL(file);
        return;
      }

      const reader = new FileReader();
      reader.onload = function(ev) {
        const img = new Image();
        img.onload = function() {
          const canvas = document.createElement('canvas');
          const maxDim = 1150;
          let w = img.width, h = img.height;
          if (w > maxDim || h > maxDim) {
            if (w > h) { h = Math.round((h * maxDim) / w); w = maxDim; }
            else { w = Math.round((w * maxDim) / h); h = maxDim; }
          }
          canvas.width = w;
          canvas.height = h;
          const ctx = canvas.getContext('2d');
          ctx.drawImage(img, 0, 0, w, h);

          let quality = 0.72;
          let dataUrl = canvas.toDataURL('image/jpeg', quality);
          while (dataUrl.length > 210000 && quality > 0.35) {
            quality -= 0.1;
            dataUrl = canvas.toDataURL('image/jpeg', quality);
          }
          resolve(dataUrl);
        };
        img.onerror = () => reject(new Error('படத்தைச் செயலாக்க முடியவில்லை'));
        img.src = ev.target.result;
      };
      reader.readAsDataURL(file);
    });
  };
})();

// ===== 🧑‍💼 HRMS TOP MENU BUTTON (ALL LOGGED-IN STAFF) =====
(function initHrmsNavButton() {
  if (window._mgHrmsNavBtnInit) return;
  window._mgHrmsNavBtnInit = true;

  function ensureHrmsButton() {
    const navBox = document.getElementById('navButtonsContainer');
    if (!navBox || navBox.children.length === 0) return;

    const u = window.currentUser || JSON.parse(localStorage.getItem('gold_app_user') || 'null');
    let btn = document.getElementById('btn_hrmsPortalNav');

    if (!u || !u.id) {
      if (btn) btn.remove();
      return;
    }

    if (!btn) {
      btn = document.createElement('button');
      btn.type = 'button';
      btn.id = 'btn_hrmsPortalNav';
      btn.innerHTML = '🧑‍💼 HRMS';
      btn.className = 'px-3.5 py-1.5 text-xs font-black rounded-xl cursor-pointer';
      btn.style.cssText = 'background:linear-gradient(135deg,#059669,#047857);color:#ffffff;border:1.5px solid #6ee7b7;font-weight:900;cursor:pointer;';
      btn.onclick = function() {
        localStorage.setItem('gold_app_user', JSON.stringify(u));
        sessionStorage.setItem('gold_app_user', JSON.stringify(u));
        window.location.href = '/hrms?t=' + Date.now();
      };
      navBox.appendChild(btn);
    }
  }

  setInterval(ensureHrmsButton, 1500);
  setTimeout(ensureHrmsButton, 500);
})();

// ===== 🔐 TELEGRAM LOGIN OTP INTERCEPTOR (PASSWORD LOGIN-க்கு மட்டும்) =====
(function setupTelegramLoginOtp() {
  if (window._mgTelegramOtpReady) return;
  window._mgTelegramOtpReady = true;

  const origFetch = window.fetch.bind(window);

  function askTelegramOtpModal(staffId, username, password) {
    return new Promise((resolve) => {
      document.getElementById('mg_tg_otp_modal')?.remove();
      const wrap = document.createElement('div');
      wrap.id = 'mg_tg_otp_modal';
      wrap.style.cssText = 'position:fixed;inset:0;background:rgba(15,23,42,0.82);z-index:99999;display:flex;align-items:center;justify-content:center;padding:16px;';
      wrap.innerHTML = `
        <div style="background:#fff;border:3px solid #d4af37;border-radius:20px;max-width:380px;width:100%;padding:22px;box-shadow:0 20px 50px rgba(0,0,0,0.4);font-family:system-ui,sans-serif;">
          <h3 style="margin:0 0 6px;color:#4a1566;font-size:17px;font-weight:900;">🔐 Telegram Login OTP</h3>
          <p style="margin:0 0 14px;color:#475569;font-size:12px;">உங்கள் Telegram-க்கு அனுப்பப்பட்ட 6 இலக்க OTP எண்ணை உள்ளிடவும் (5 நிமிடம் செல்லுபடியாகும்).</p>
          <input id="mg_tg_otp_input" type="text" maxlength="6" inputmode="numeric" placeholder="6 இலக்க OTP"
            style="width:100%;box-sizing:border-box;padding:12px;font-size:20px;font-weight:900;letter-spacing:6px;text-align:center;border:2px solid #723a91;border-radius:12px;margin-bottom:10px;" />
          <div id="mg_tg_otp_err" style="color:#dc2626;font-size:12px;font-weight:700;min-height:18px;margin-bottom:10px;"></div>
          <div style="display:flex;gap:8px;justify-content:flex-end;">
            <button type="button" id="mg_tg_otp_cancel" style="padding:9px 14px;border-radius:10px;border:none;background:#e2e8f0;color:#1e293b;font-weight:700;cursor:pointer;">ரத்து</button>
            <button type="button" id="mg_tg_otp_verify" style="padding:9px 18px;border-radius:10px;border:none;background:linear-gradient(135deg,#723a91,#4a1566);color:#f7dc7c;font-weight:900;cursor:pointer;">✅ சரிபார் & உள்நுழை</button>
          </div>
        </div>
      `;
      document.body.appendChild(wrap);

      const inp = document.getElementById('mg_tg_otp_input');
      const errBox = document.getElementById('mg_tg_otp_err');
      const btnVer = document.getElementById('mg_tg_otp_verify');
      inp.focus();

      document.getElementById('mg_tg_otp_cancel').onclick = () => { wrap.remove(); resolve(false); };

      async function doVerify() {
        const code = (inp.value || '').trim();
        if (code.length < 6) { errBox.innerText = '6 இலக்க OTP-ஐ முழுமையாக உள்ளிடவும்.'; return; }
        btnVer.disabled = true; btnVer.innerText = '⏳ சரிபார்க்கிறது...';
        errBox.innerText = '';
        try {
          const vRes = await origFetch('/api/auth/telegram-otp/verify', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ staff_id: staffId, otp_code: code })
          });
          const vOut = await vRes.json();
          if (vRes.ok && vOut.status === 'verified') {
            wrap.remove();
            resolve(true);
          } else {
            errBox.innerText = vOut.detail || 'தவறான OTP!';
            btnVer.disabled = false; btnVer.innerText = '✅ சரிபார் & உள்நுழை';
          }
        } catch (e) {
          errBox.innerText = 'இணைப்புப் பிழை!';
          btnVer.disabled = false; btnVer.innerText = '✅ சரிபார் & உள்நுழை';
        }
      }

      btnVer.onclick = doVerify;
      inp.onkeydown = (ev) => { if (ev.key === 'Enter') doVerify(); };
    });
  }

  window.fetch = async function(input, init) {
    const url = typeof input === 'string' ? input : (input && input.url ? input.url : '');
    const method = String((init && init.method) || 'GET').toUpperCase();

    if (method === 'POST' && /login/i.test(url) && !/telegram-otp/i.test(url)) {
      try {
        let bodyObj = {};
        if (init && init.body) {
          if (typeof init.body === 'string') {
            try { bodyObj = JSON.parse(init.body); } catch (e) {
              const sp = new URLSearchParams(init.body);
              bodyObj = { username: sp.get('username') || sp.get('user'), password: sp.get('password') || sp.get('pass') };
            }
          } else if (init.body instanceof FormData) {
            bodyObj = { username: init.body.get('username') || init.body.get('user'), password: init.body.get('password') || init.body.get('pass') };
          }
        }
        const uname = String(bodyObj.username || bodyObj.user || '').trim();
        const upass = String(bodyObj.password || bodyObj.pass || '').trim();
        if (uname && upass) {
          const otpRes = await origFetch('/api/auth/telegram-otp/send', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username: uname, password: upass })
          });
          const otpOut = await otpRes.json();

          if (!otpRes.ok) {
            return new Response(JSON.stringify({ detail: otpOut.detail || 'Login OTP பிழை' }), {
              status: otpRes.status, headers: { 'Content-Type': 'application/json' }
            });
          }

          if (otpOut.status === 'otp_sent') {
            const ok = await askTelegramOtpModal(otpOut.staff_id, uname, upass)
            if (!ok) {
              return new Response(JSON.stringify({ detail: 'OTP சரிபார்ப்பு ரத்து செய்யப்பட்டது.' }), {
                status: 401, headers: { 'Content-Type': 'application/json' }
              });
            }
          }
        }
      } catch (e) {}
    }
    return origFetch(input, init);
  };
})();
