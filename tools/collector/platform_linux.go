package main

import (
	"os"
	"syscall"
)

func console()                {}
func link(s os.FileInfo) bool { return s.Mode()&os.ModeSymlink != 0 }
func local(p string) bool     { return true }
func free(p string) uint64 {
	var s syscall.Statfs_t
	if syscall.Statfs(p, &s) != nil {
		return 0
	}
	return s.Bavail * uint64(s.Bsize)
}
