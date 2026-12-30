package main

import (
	"bufio"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"
)

func openDir(p string) (*os.Root, error) {
	if !filepath.IsAbs(p) || !local(p) {
		return nil, invalid
	}
	p = filepath.Clean(p)
	for q := p; ; q = filepath.Dir(q) {
		if q == filepath.Dir(q) {
			break
		}
		if !safe(filepath.Base(q)) {
			return nil, invalid
		}
	}
	// Walk from the volume down, checking each component before descending.
	vol := filepath.VolumeName(p) + string(os.PathSeparator)
	dir := vol
	for _, s := range strings.Split(strings.TrimPrefix(p, vol), string(os.PathSeparator)) {
		dir = filepath.Join(dir, s)
		st, e := os.Lstat(dir)
		if e != nil || link(st) || !st.IsDir() {
			return nil, invalid
		}
	}
	return os.OpenRoot(p)
}
func locate(base string) string {
	if base == "" || !filepath.IsAbs(base) || !local(base) {
		return ""
	}
	for _, sub := range []string{"", "csgo", "game/csgo", "steamapps/common/Counter-Strike Global Offensive/game/csgo"} {
		p := filepath.Join(base, sub)
		r, e := openDir(p)
		if e != nil {
			continue
		}
		s, e := inspect(r, pak)
		r.Close()
		if e == nil && s.Mode().IsRegular() {
			return p
		}
	}
	return ""
}
func auto() string {
	for _, key := range []string{"ProgramFiles(x86)", "ProgramFiles"} {
		base := filepath.Join(os.Getenv(key), "Steam")
		if p := locate(base); p != "" {
			return p
		}
		r, e := openDir(base)
		if e != nil {
			continue
		}
		f, e := regular(r, "steamapps/libraryfolders.vdf")
		r.Close()
		if e != nil {
			continue
		}
		b, e := io.ReadAll(io.LimitReader(f, 1<<20))
		f.Close()
		if e != nil {
			continue
		}
		re := regexp.MustCompile("(?i)\"path\"\\s+\"([^\"]+)\"")
		for _, m := range re.FindAllSubmatch(b, 64) {
			if p := locate(strings.ReplaceAll(string(m[1]), "\\\\", "\\")); p != "" {
				return p
			}
		}
	}
	return ""
}
func summary(r *report) {
	fmt.Println("Статусы:", r.Counts, "• неизвестно дополнительно:", len(r.Unknown))
}
func run(in *bufio.Scanner, base string) error {
	fmt.Println("Aqviro 3D Resource Collector  •  Windows x64\nЗакройте игру и приостановите обновления Steam. Только локальная работа.")
	p := auto()
	if p != "" {
		fmt.Println("Найдено:", p, "\nEnter — принять найденную папку.")
	}
	fmt.Println("Или вставьте полный путь к папке CS2 либо game\\csgo и нажмите Enter:")
	if !in.Scan() {
		return nil
	}
	if s := strings.Trim(strings.TrimSpace(in.Text()), "\""); s != "" {
		p = locate(s)
	}
	if p == "" {
		return fmt.Errorf("папка с pak01_dir.vpk не найдена или недоступна")
	}
	// Keep output outside the installation, including when the EXE was unpacked inside it.
	game := p
	if strings.EqualFold(filepath.Base(p), "csgo") && strings.EqualFold(filepath.Base(filepath.Dir(p)), "game") {
		game = filepath.Dir(filepath.Dir(p))
	}
	if strings.HasPrefix(strings.ToLower(base)+string(os.PathSeparator), strings.ToLower(game)+string(os.PathSeparator)) || strings.Contains(strings.ToLower(filepath.ToSlash(base))+"/", "/steamapps/") {
		return fmt.Errorf("распакуйте программу вне игры и Steam")
	}
	src, e := openDir(p)
	if e != nil {
		return invalid
	}
	defer src.Close()
	dst, e := openDir(base)
	if e != nil {
		return invalid
	}
	defer dst.Close()
	fmt.Println("Проверка индекса и карт без записи. Это может занять несколько минут…")
	r, e := inventory(src, dst)
	if e != nil {
		return fmt.Errorf("не удалось безопасно прочитать индекс или превышен лимит")
	}
	fmt.Println("SHA-256 индекса:", r.IndexSHA256)
	if r.SameIndex {
		fmt.Println("Индекс совпал с эталоном.")
	} else {
		fmt.Println("Другая ревизия. Сравниваются только точные корни. Не смешивайте версии.")
	}
	stats := map[string]int64{}
	for _, a := range r.Items {
		if a.Status == "planned" {
			stats[a.Category] += a.Size
		}
		if strings.HasPrefix(a.Category, "FX/") || a.Category == "map" || a.Category == "physics" || a.Status == "errors" {
			fmt.Println(a.Category, a.Status, a.Path, a.Source, a.Size, a.Reason)
		}
	}
	fmt.Println("К сбору по категориям, байт:", stats)
	summary(r)
	fmt.Println("Назначение:", filepath.Join(base, r.folder()))
	fmt.Printf("Всего %d байт, свободно %d байт. Файлы останутся на этом устройстве.\n", r.PlannedBytes, free(base))
	fmt.Println("1 — собрать и записать отчёт • 2 — только отчёт о плане • Enter — выйти без записи")
	if !in.Scan() {
		return nil
	}
	switch strings.TrimSpace(in.Text()) {
	case "1":
		if r.collect(src, dst) != nil {
			return fmt.Errorf("проверьте ревизию, лимит 2 ГиБ и запас места 256 МиБ")
		}
	case "2":
	default:
		return nil
	}
	b, e := json.MarshalIndent(r, "", "  ")
	if e != nil {
		return e
	}
	n := r.folder() + "/report-" + time.Now().UTC().Format("20060102-150405.000000000") + ".json"
	if save(dst, n, b) != nil {
		return fmt.Errorf("ошибка записи отчёта, проверьте права на папку и место")
	}
	summary(r)
	fmt.Println("Отчёт:", filepath.Join(base, n), "\nПроверьте missing, errors и unknown. Полнота 3D не гарантирована.")
	if r.Counts["errors"] > 0 {
		return fmt.Errorf("часть файлов не прошла проверку или запись")
	}
	return nil
}
func main() {
	console()
	in := bufio.NewScanner(os.Stdin)
	exe, e := os.Executable()
	if e == nil {
		e = run(in, filepath.Dir(exe))
	}
	if e != nil {
		fmt.Println("Ошибка:", e)
	}
	fmt.Println("Enter — закрыть")
	in.Scan()
	if e != nil {
		os.Exit(1)
	}
}
