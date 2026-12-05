import pytest

from app.config.settings import settings


@pytest.fixture(autouse=True)
def _super_admin_mfa_off_by_default(monkeypatch):
    """Most tests just need a Super Admin token. Tests of the MFA flow switch this back on explicitly."""
    monkeypatch.setattr(settings, "SUPERADMIN_MFA_REQUIRED", False)


@pytest.fixture(autouse=True)
def _free_trial_off_by_default(monkeypatch):
    """Test students are created "now", so the sign-up free trial would give them every Pro feature.
    Most tests check the free plan itself; tests of the trial (test_free_trial.py) switch it back on."""
    from app.services.site_settings_service import SiteSettingsService

    async def no_trial(self) -> int:
        return 0

    monkeypatch.setattr(SiteSettingsService, "get_free_trial_days", no_trial)
