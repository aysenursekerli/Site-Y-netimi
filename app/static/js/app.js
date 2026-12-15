document.addEventListener('DOMContentLoaded', () => {
  // 1. Yaya / Araç seçiminde plaka alanını dinamik göster/gizle
  document.querySelectorAll('[data-entry-toggle-form]').forEach((form) => {
    const radios = form.querySelectorAll('input[name="entry_type"]');
    const plateGroup = form.querySelector('[data-plate-group]');
    const plateInput = form.querySelector('input[name="plate_number"]');

    const syncPlateVisibility = () => {
      const checked = form.querySelector('input[name="entry_type"]:checked');
      if (!checked || !plateGroup) return;
      const isVehicle = checked.value === 'Araç';
      plateGroup.classList.toggle('d-none', !isVehicle);
      if (plateInput) {
        plateInput.required = isVehicle;
        if (!isVehicle) {
          plateInput.value = '';
        }
      }
    };

    radios.forEach((r) => r.addEventListener('change', syncPlateVisibility));
    syncPlateVisibility();
  });

  // 2. Yönetici aidat ekleme: Tek daire / Toplu seçim toggle
  const duesScopeSelect = document.getElementById('duesScopeSelect');
  const singleAptWrapper = document.getElementById('singleAptWrapper');
  if (duesScopeSelect && singleAptWrapper) {
    const syncDuesScope = () => {
      const isSingle = duesScopeSelect.value === 'single';
      singleAptWrapper.classList.toggle('d-none', !isSingle);
      const aptSelect = singleAptWrapper.querySelector('select');
      if (aptSelect) aptSelect.required = isSingle;
    };
    duesScopeSelect.addEventListener('change', syncDuesScope);
    syncDuesScope();
  }

  // 3. Yönetici kullanıcı ekleme: Sakin seçiliyse daire zorunlu
  const userRoleSelect = document.getElementById('userRoleSelect');
  const userAptWrapper = document.getElementById('userAptWrapper');
  if (userRoleSelect && userAptWrapper) {
    const syncRoleApt = () => {
      const isResident = userRoleSelect.value === 'Sakin';
      userAptWrapper.classList.toggle('d-none', !isResident);
      const aptSelect = userAptWrapper.querySelector('select');
      if (aptSelect) aptSelect.required = isResident;
    };
    userRoleSelect.addEventListener('change', syncRoleApt);
    syncRoleApt();
  }

  // 4. Güvenlik ekranı anlık içeridekiler canlı arama filtresi
  const liveSearchInput = document.getElementById('activeInsideLiveSearch');
  if (liveSearchInput) {
    liveSearchInput.addEventListener('input', () => {
      const term = liveSearchInput.value.trim().toLocaleLowerCase('tr-TR');
      document.querySelectorAll('[data-inside-item]').forEach((item) => {
        const hay = (item.getAttribute('data-search-text') || '').toLocaleLowerCase('tr-TR');
        item.classList.toggle('d-none', term.length > 0 && !hay.includes(term));
      });
    });
  }

  // 5. Login sayfası tek tıkla demo kullanıcı doldurma
  document.querySelectorAll('[data-demo-fill]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const userField = document.getElementById('loginIdentifier');
      const passField = document.getElementById('loginPassword');
      if (userField && passField) {
        userField.value = btn.getAttribute('data-username') || '';
        passField.value = btn.getAttribute('data-password') || '';
        userField.focus();
      }
    });
  });

  // 6. Güvenlik hızlı giriş ekranı: Plaka öncelikli akıllı dinamik form (AJAX)
  const plateLookupInput = document.getElementById('securityPlateInput');
  const visitorFieldsGroup = document.getElementById('visitorFieldsGroup');
  const aptSelect = document.getElementById('securityAptSelect');
  const visitorNameInput = document.getElementById('securityVisitorNameInput');
  const residentAlert = document.getElementById('residentVehicleAlert');
  const residentMeta = document.getElementById('residentVehicleMeta');
  const residentNote = document.getElementById('residentVehicleNote');
  const unregisteredHint = document.getElementById('unregisteredPlateHint');
  const plateInitialHint = document.getElementById('plateInitialHint');
  const pedestrianOnlyHint = document.getElementById('pedestrianOnlyHint');
  const pedestrianResidentMatch = document.getElementById('pedestrianResidentMatch');
  const pedestrianResidentList = document.getElementById('pedestrianResidentList');
  const submitBtn = document.getElementById('securityEntrySubmitBtn');
  const submitLabel = document.getElementById('securityEntrySubmitLabel');

  if (plateLookupInput && visitorFieldsGroup && submitBtn) {
    const form = plateLookupInput.closest('form');
    const lookupUrl = plateLookupInput.getAttribute('data-lookup-url');
    const entryRadios = form ? form.querySelectorAll('input[name="entry_type"]') : [];
    let lookupTimer = null;
    let requestSeq = 0;
    let autoFilledFromResident = false;

    const setVisitorFieldsVisible = (visible) => {
      visitorFieldsGroup.classList.toggle('d-none', !visible);
      if (visitorNameInput) visitorNameInput.required = visible;
      if (aptSelect) aptSelect.required = visible;
    };

    const clearAutoFilledVisitor = () => {
      if (!autoFilledFromResident) return;
      if (visitorNameInput) visitorNameInput.value = '';
      if (aptSelect) aptSelect.value = '';
      autoFilledFromResident = false;
    };

    const hidePedestrianMatch = () => {
      if (pedestrianResidentMatch) pedestrianResidentMatch.classList.add('d-none');
      if (pedestrianResidentList) pedestrianResidentList.textContent = '';
    };

    const setInitialVehicleState = () => {
      clearAutoFilledVisitor();
      hidePedestrianMatch();
      if (residentAlert) residentAlert.classList.add('d-none');
      if (unregisteredHint) unregisteredHint.classList.add('d-none');
      if (pedestrianOnlyHint) pedestrianOnlyHint.classList.add('d-none');
      if (plateInitialHint) plateInitialHint.classList.remove('d-none');
      setVisitorFieldsVisible(false);
      submitBtn.disabled = true;
      if (submitLabel) submitLabel.textContent = 'Plaka Girin';
    };

    const setPedestrianState = () => {
      clearAutoFilledVisitor();
      if (residentAlert) residentAlert.classList.add('d-none');
      if (unregisteredHint) unregisteredHint.classList.add('d-none');
      if (plateInitialHint) plateInitialHint.classList.add('d-none');
      if (pedestrianOnlyHint) pedestrianOnlyHint.classList.remove('d-none');
      setVisitorFieldsVisible(true);
      submitBtn.disabled = false;
      if (submitLabel) submitLabel.textContent = 'Yaya Girişi Oluştur';
    };

    const setMatchedResidentState = (data) => {
      hidePedestrianMatch();
      if (plateInitialHint) plateInitialHint.classList.add('d-none');
      if (unregisteredHint) unregisteredHint.classList.add('d-none');
      if (pedestrianOnlyHint) pedestrianOnlyHint.classList.add('d-none');
      if (residentAlert) residentAlert.classList.remove('d-none');
      if (residentMeta) {
        residentMeta.textContent = `${data.resident_name}${data.apartment_label ? ' · ' + data.apartment_label : ''}`;
      }
      if (residentNote) {
        residentNote.textContent = data.vehicle_note || '';
      }
      // Kayıtlı sakinlerde isim/daire alanları gizli kalır, değerler arka planda set edilir
      setVisitorFieldsVisible(false);
      if (aptSelect && data.apartment_id) aptSelect.value = String(data.apartment_id);
      if (visitorNameInput) visitorNameInput.value = data.resident_name || '';
      autoFilledFromResident = true;
      submitBtn.disabled = false;
      if (submitLabel) submitLabel.textContent = 'Sakin Girişini Kaydet';
    };

    const setUnregisteredVehicleState = () => {
      clearAutoFilledVisitor();
      hidePedestrianMatch();
      if (plateInitialHint) plateInitialHint.classList.add('d-none');
      if (residentAlert) residentAlert.classList.add('d-none');
      if (pedestrianOnlyHint) pedestrianOnlyHint.classList.add('d-none');
      if (unregisteredHint) unregisteredHint.classList.remove('d-none');
      setVisitorFieldsVisible(true);
      submitBtn.disabled = false;
      if (submitLabel) submitLabel.textContent = 'Ziyaretçi Araç Girişi Oluştur';
    };

    const runPlateLookup = () => {
      const checked = form ? form.querySelector('input[name="entry_type"]:checked') : null;
      if (checked && checked.value !== 'Araç') {
        setPedestrianState();
        return;
      }

      const normalized = plateLookupInput.value.replace(/\s+/g, '').toUpperCase();
      if (normalized.length < 4 || !lookupUrl) {
        setInitialVehicleState();
        return;
      }

      const mySeq = ++requestSeq;
      clearTimeout(lookupTimer);
      lookupTimer = setTimeout(async () => {
        try {
          const res = await fetch(`${lookupUrl}?plaka=${encodeURIComponent(normalized)}`, {
            headers: { 'Accept': 'application/json' },
          });
          if (!res.ok || mySeq !== requestSeq) return;
          const data = await res.json();
          if (data.found) {
            setMatchedResidentState(data);
          } else {
            setUnregisteredVehicleState();
          }
        } catch (_err) {
          setUnregisteredVehicleState();
        }
      }, 200);
    };

    plateLookupInput.addEventListener('input', runPlateLookup);
    entryRadios.forEach((r) => {
      r.addEventListener('change', () => {
        if (r.checked && r.value === 'Yaya') {
          setPedestrianState();
        } else if (r.checked && r.value === 'Araç') {
          runPlateLookup();
        }
      });
    });

    // Yaya girişinde ad-soyad yazarken kayıtlı site sakini doğrulaması (AJAX)
    if (visitorNameInput && pedestrianResidentMatch) {
      const residentLookupUrl = visitorNameInput.getAttribute('data-resident-lookup-url');
      let nameTimer = null;
      let nameSeq = 0;

      visitorNameInput.addEventListener('input', () => {
        const checked = form ? form.querySelector('input[name="entry_type"]:checked') : null;
        if (!checked || checked.value !== 'Yaya' || !residentLookupUrl) {
          hidePedestrianMatch();
          return;
        }
        const term = visitorNameInput.value.trim();
        if (term.length < 3) {
          hidePedestrianMatch();
          return;
        }
        const mySeq = ++nameSeq;
        clearTimeout(nameTimer);
        nameTimer = setTimeout(async () => {
          try {
            const res = await fetch(`${residentLookupUrl}?ad=${encodeURIComponent(term)}`, {
              headers: { 'Accept': 'application/json' },
            });
            if (!res.ok || mySeq !== nameSeq) return;
            const data = await res.json();
            if (data.matches && data.matches.length > 0) {
              pedestrianResidentMatch.classList.remove('d-none');
              if (pedestrianResidentList) {
                pedestrianResidentList.textContent = data.matches
                  .map((m) => `${m.resident_name} (${m.apartment_label})`)
                  .join(' · ');
              }
            } else {
              hidePedestrianMatch();
            }
          } catch (_err) {
            hidePedestrianMatch();
          }
        }, 220);
      });
    }

    // İlk yükleme durumu
    runPlateLookup();
  }

  // 7. Flash mesajlarını 6 saniye sonra yumuşakça gizle
  setTimeout(() => {
    document.querySelectorAll('.alert.auto-dismiss').forEach((el) => {
      const bsAlert = window.bootstrap ? window.bootstrap.Alert.getOrCreateInstance(el) : null;
      if (bsAlert) bsAlert.close();
    });
  }, 6000);
});
