package parser

import "testing"

func TestProjectileClassType(t *testing.T) {
	for name, want := range map[string]string{
		"CHEGrenadeProjectile":    "hegrenade",
		"CSmokeGrenadeProjectile": "smoke",
		"CFlashbangProjectile":    "flashbang",
		"CDecoyProjectile":        "decoy",
		"CMolotovProjectile":      "unknown",
		"":                        "unknown",
	} {
		if got := projectileClassType(name); got != want {
			t.Errorf("%s: got %s, want %s", name, got, want)
		}
	}
}
