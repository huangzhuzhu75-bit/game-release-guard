package main

import "testing"

func TestUIHelpStopsBeforeServing(t *testing.T) {
	for _, command := range []string{"ui", "gui"} {
		for _, help := range []string{"-h", "--help"} {
			// An invalid listen address makes any fall-through fail without opening a socket.
			if code := run([]string{command, "--no-open", "--listen", "invalid", help}); code != 0 {
				t.Errorf("%s %s returned %d, want 0", command, help, code)
			}
		}
	}
}
