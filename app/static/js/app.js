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

  // 6. Flash mesajlarını 6 saniye sonra yumuşakça gizle
  setTimeout(() => {
    document.querySelectorAll('.alert.auto-dismiss').forEach((el) => {
      const bsAlert = window.bootstrap ? window.bootstrap.Alert.getOrCreateInstance(el) : null;
      if (bsAlert) bsAlert.close();
    });
  }, 6000);
});
