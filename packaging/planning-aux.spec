%{!?planning_user:%{error:Define planning_user as the Linux account owning the pass entries}}

Name:           planning-aux
Version:        0.1.0
Release:        2%{?dist}
Summary:        Synchronize care schedules with Google Calendar
License:        LicenseRef-Proprietary
URL:            https://github.com/sebnic/AuxiliaireDeViePlanning
Source0:        planning_aux-%{version}.tar.gz
BuildArch:      noarch

BuildRequires:  python3-devel
BuildRequires:  pyproject-rpm-macros
BuildRequires:  systemd-rpm-macros
Requires:       pass
Requires:       gnupg2
Requires:       tzdata
Requires:       systemd
Requires(pre):  /usr/bin/getent
Requires(post): /usr/bin/loginctl
Requires(post): /usr/bin/systemctl
Requires(preun): /usr/bin/systemctl
Requires(preun): /usr/bin/runuser
Requires(postun): /usr/bin/systemctl

%description
Synchronizes Famille Services and Azae schedules with separate Google calendars.
Secrets remain in the configured user's pass store. Installs and enables a user
timer for %{planning_user}, running at 18:00 Europe/Paris on the last day of
each month, with catch-up after downtime.

%prep
%autosetup -n planning_aux-%{version}

%generate_buildrequires
%pyproject_buildrequires -x dev

%build
%pyproject_wheel

%install
%pyproject_install
%pyproject_save_files planning_aux
install -Dpm 0644 packaging/planning-aux-monthly.service \
    %{buildroot}%{_userunitdir}/planning-aux-monthly.service
install -Dpm 0644 packaging/planning-aux-monthly.timer \
    %{buildroot}%{_userunitdir}/planning-aux-monthly.timer

%check
%pytest

%pre
if ! getent passwd '%{planning_user}' >/dev/null; then
    echo 'The configured planning user does not exist: %{planning_user}' >&2
    exit 1
fi

%post
if ! loginctl enable-linger '%{planning_user}'; then
    echo 'Unable to enable the user manager at boot for %{planning_user}.' >&2
    exit 1
fi
if ! systemctl --user --machine='%{planning_user}@.host' daemon-reload ||
   ! systemctl --user --machine='%{planning_user}@.host' enable --now planning-aux-monthly.timer; then
    echo 'Monthly timer activation failed. Enable it from the configured user session.' >&2
    exit 1
fi

%preun
if [ "$1" -eq 0 ]; then
    if ! runuser -u '%{planning_user}' -- systemctl --user --no-reload disable planning-aux-monthly.timer; then
        echo 'Unable to remove the user timer enablement.' >&2
        exit 1
    fi
    if ! systemctl --user --machine='%{planning_user}@.host' stop \
        planning-aux-monthly.timer planning-aux-monthly.service; then
        echo 'Unable to stop the monthly task. Stop it before uninstalling.' >&2
        exit 1
    fi
fi

%postun
if ! systemctl --user --machine='%{planning_user}@.host' daemon-reload; then
    echo 'User manager reload failed; reload it from the configured user session.' >&2
fi

%files -f %{pyproject_files}
%doc README.md docs packaging
%{_bindir}/planning-aux
%{_userunitdir}/planning-aux-monthly.service
%{_userunitdir}/planning-aux-monthly.timer

%changelog
* Wed Dec 09 2026 Planning Aux contributors - 0.1.0-2
- Request Azae schedules through the inclusive last day of the month.

* Sun Dec 06 2026 Planning Aux contributors - 0.1.0-1
- Package monthly multi-source synchronization and a persistent user timer.
