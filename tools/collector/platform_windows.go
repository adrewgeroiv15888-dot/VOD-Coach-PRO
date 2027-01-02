package main

import (
	"os"
	"path/filepath"
	"syscall"
	"unsafe"
)

var kernel = syscall.NewLazyDLL("kernel32.dll")

func console() {
	kernel.NewProc("SetConsoleCP").Call(65001)
	kernel.NewProc("SetConsoleOutputCP").Call(65001)
}
func link(s os.FileInfo) bool {
	d, ok := s.Sys().(*syscall.Win32FileAttributeData)
	return !ok || d.FileAttributes&syscall.FILE_ATTRIBUTE_REPARSE_POINT != 0
}
func local(p string) bool {
	v := filepath.VolumeName(p)
	if len(v) != 2 || v[1] != ':' {
		return false
	}
	w, e := syscall.UTF16PtrFromString(v + "\\")
	if e != nil {
		return false
	}
	t, _, _ := kernel.NewProc("GetDriveTypeW").Call(uintptr(unsafe.Pointer(w)))
	return t == 3 || t == 2
}
func free(p string) uint64 {
	w, e := syscall.UTF16PtrFromString(p)
	if e != nil {
		return 0
	}
	var n uint64
	ok, _, _ := kernel.NewProc("GetDiskFreeSpaceExW").Call(uintptr(unsafe.Pointer(w)), uintptr(unsafe.Pointer(&n)), 0, 0)
	if ok == 0 {
		return 0
	}
	return n
}
