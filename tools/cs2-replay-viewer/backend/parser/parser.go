package parser

import (
	"crypto/sha256"
	"fmt"
	"io"
	"os"
	"sort"
	"time"

	demoinfocs "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/common"
	events "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/events"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/msg"
)

const playerFrameSampleRate = 16 // target player samples per second; cadence adapts to the demo tick rate.

// ThrowEvidence records the projectile creation callback, not destruction or detonation.
// Private local report only. No protobuf or Clean fields.
type ThrowEvidence struct {
	Tick     int
	SteamID  uint64
	Kind     string
	Position *[3]float32
}
type ReplayData struct {
	ObjectDeaths     []MapObjectDeath `json:"ObjectDeaths,omitempty"`
	reviewFires      reviewFires
	Throws           []ThrowEvidence `json:"-"`
	VoicePackets     int
	DamageMeasured   bool
	Header           DemoHeader
	Players          []PlayerInfo
	Rounds           []RoundData
	Kills            []KillEvent
	DamageEvents     []DamageEvent
	ShotEvents       []ShotEvent
	Nades            []NadeEvent
	Flashes          []FlashEvent
	Noises           []NoiseEvent
	Bombs            []BombEvent
	DroppedEquipment []DroppedEquipment
	PlayerFrames     []PlayerFrame
	Map              MapData
}

type DemoHeader struct {
	MapName         string
	TickRate        int
	TotalTicks      int
	ServerName      string
	PlaybackTime    float64
	BombTimeSeconds float32
}

type scoreboardRow struct {
	Kills, Deaths, Assists, Damage, Tick int
}

func readBoard(p *common.Player, tick int) *scoreboardRow {
	if p.Entity == nil || p.SteamID64 == 0 {
		return nil
	}
	var values [4]int
	for i, key := range []string{"Kills", "Deaths", "Assists", "Damage"} {
		v, ok := p.Entity.PropertyValue("m_pActionTrackingServices.m_i" + key)
		if !ok || v.Any == nil {
			return nil
		}
		values[i] = v.Int()
		if values[i] < 0 {
			return nil
		}
	}
	return &scoreboardRow{values[0], values[1], values[2], values[3], tick}
}

type PlayerInfo struct {
	RecordedBot             bool `json:"-"` // Local roster only. Never infer this from a slot, name or pawn.
	DamageAudit             *damageAudit
	Board                   *scoreboardRow
	KASTRounds              int
	StatsAvailable          bool
	SteamID                 uint64
	Name                    string
	Team                    int
	Kills                   int
	Deaths                  int
	Assists                 int
	ADR                     float64
	KAST                    int
	Score                   int
	TotalDamage             int
	RoundsPlayed            int
	UtilityDamage           int
	UtilityDamageTaken      int
	UtilityThrows           int
	UtilityRoundsWithThrows int
	EnemiesFlashed          int
	FlashAssists            int
}

// RoundCredit is private evidence at the scoring event, before playback padding.
type RoundCredit struct {
	Side        int
	Contributed bool
}

type RoundData struct {
	Credits              map[uint64]RoundCredit `json:"-"`
	RoundNumber          int
	StartTick            int
	EndTick              int
	WinnerTeam           int
	WinReason            string
	KillCount            int
	FreezetimeEndTick    int
	KnifeOnly            bool
	TeamTEquipmentValue  int
	TeamCTEquipmentValue int
	TeamTPlayers         int
	TeamCTPlayers        int
	EconomyKnown         bool
	PlayerBuys           []PlayerBuy
}

type PlayerBuy struct {
	Tick           int
	AfterFreeze    *PlayerBuy `json:",omitempty"`
	SteamID        uint64
	Name           string
	Team           int
	Money          int
	Spent          *int
	EquipmentValue int
	Armor          int
	Helmet         bool
	DefuseKit      bool
	Weapons        []string
}

type KillEvent struct {
	Tick              int
	KillerSteamID     uint64
	VictimSteamID     uint64
	AssisterSteamID   uint64
	Weapon            string
	IsHeadshot        bool
	AssistedByFlash   bool
	AttackerBlind     bool
	KillerAirborne    bool
	NoScope           bool
	ThroughSmoke      bool
	PenetratedObjects int
	KillerX           float32
	KillerY           float32
	VictimX           float32
	VictimY           float32
}

type ShotEvent struct {
	Tick           int
	PlayerSteamID  uint64
	Weapon         string
	X              float32
	Y              float32
	Z              float32
	Yaw            float32
	Pitch          float32
	EyeX           float32
	EyeY           float32
	EyeZ           float32
	HasEyePosition bool
	glockSingle    bool
}

type DamageEvent struct {
	HealthBefore             *int
	ReportedTaken            int
	HealthAfter              int
	AttackerTeam, VictimTeam int

	Tick              int
	AttackerSteamID   uint64
	VictimSteamID     uint64
	Weapon            string
	DamageHealth      int
	DamageHealthTaken int
	DamageArmor       int
}

type NadeEvent struct {
	Tick           int
	ThrowerSteamID uint64
	NadeType       string
	StartX         float32
	StartY         float32
	StartZ         float32
	EndX           float32
	EndY           float32
	EndZ           float32
	Trajectory     []TrajectoryPoint
	Trajectory3D   []TrajectoryPoint
	DetonationTick int
	FadeTick       int
	SmokeEndSource string `json:",omitempty"`
	EffectRadius   float32
	ThrowerTeam    int

	// Private evidence for direct local review. Never serialized into JSON or PB.
	fireTrack                *fireTrack
	fireStarted, fireInvalid bool
	fireEnd                  int
}

type TrajectoryPoint struct {
	Tick int
	X    float32
	Y    float32
	Z    float32
}

type PlayerFrame struct {
	SpottedBy         []uint64
	FlashActive       bool
	Tick              int
	SteamID           uint64
	X                 float32
	Y                 float32
	Z                 float32
	Yaw               float32
	Pitch             float32
	Health            int
	Armor             int
	Weapon            string
	IsAlive           bool
	Utilities         []string
	HasBomb           bool
	IsReloading       bool
	ZoomLevel         int
	Magazine, Reserve *int32
	EyeX              float32
	EyeY              float32
	EyeZ              float32
	HasEyePosition    bool
	IsDucking         bool
	OnGround          bool
	VelocityX         float32
	VelocityY         float32
	VelocityZ         float32
	HasVelocity       bool
	Team              int
	HasDefuseKit      bool
	Money             int
}

type FlashEvent struct {
	Tick            int
	PlayerSteamID   uint64
	AttackerSteamID uint64
	DurationSeconds float32
	EndTick         int
	MaxAlpha        float32
}

type NoiseEvent struct {
	Tick      int
	EndTick   int
	SteamID   uint64
	X         float32
	Y         float32
	Z         float32
	Radius    float32
	NoiseType string
}

type BombEvent struct {
	Clock         *DefuseClock `json:"Clock,omitempty"`
	Tick          int
	EventType     string
	PlayerSteamID uint64
	Site          string
	HasKit        bool
	X             float32
	Y             float32
	Z             float32
}

type DroppedEquipment struct {
	StartTick     int
	EndTick       int
	EquipmentName string
	Category      string
	X             float32
	Y             float32
	Z             float32
}

type MapData struct {
	Name   string
	PosX   float64
	PosY   float64
	Scale  float64
	Rotate float64
	Zoom   float64
	Width  int
	Height int
}

func ParseFile(path string) (*ReplayData, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, fmt.Errorf("failed to open file: %w", err)
	}
	defer f.Close()

	return parseReader(f, desktopParse)
}

// ParseReplayFile hashes the same stream consumed by the desktop PB parser.
// ParseToEnd can stop before trailing demo data. Include that suffix too.
func ParseReplayFile(path string) (*ReplayData, string, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, "", err
	}
	defer f.Close()
	digest := sha256.New()
	src := io.TeeReader(f, digest)
	replay, err := parseReader(src, desktopParse)
	if err != nil {
		return nil, "", err
	}
	if _, err = io.Copy(io.Discard, src); err != nil {
		return nil, "", err
	}
	return replay, fmt.Sprintf("%x", digest.Sum(nil)), nil
}

// ParseBrowser keeps untrusted header ticks out of the parser queue allocation.
func ParseBrowser(src io.Reader) (*ReplayData, error) {
	return parseReader(src, browserParse)
}

// ParseBrowserReview is restricted to local-import's project, pose tags and
// serialize.Clean. These consumers never expose per-frame spotting observers,
// flash state or carried item names. Preserve all event callbacks and samples.
func ParseBrowserReview(src io.Reader) (*ReplayData, error) {
	return parseReader(src, browserReview)
}

// ParseReviewReference keeps desktop frame detail for the local HTML parity
// check, including its private shot counters. ParseFile stays unchanged.
func ParseReviewReference(src io.Reader) (*ReplayData, error) {
	return parseReader(src, reviewReference)
}

type parseMode uint8

const (
	desktopParse parseMode = iota
	browserParse
	browserReview
	reviewReference
)

func parseReader(src io.Reader, mode parseMode) (*ReplayData, error) {
	bounded := mode == browserParse || mode == browserReview
	config := demoinfocs.DefaultParserConfig
	if bounded {
		config.MsgQueueBufferSize = 0
	}
	p := demoinfocs.NewParserWithConfig(src, config)
	defer p.Close()

	recorder := &frameRecorder{
		mode:                      mode,
		playerStats:               make(map[uint64]*playerStatTracker),
		damageMap:                 make(map[uint64]map[uint64]int),
		lastFrames:                make(map[uint64]PlayerFrame),
		roundStats:                make(map[int]*roundStats),
		playerRoundContributions:  make(map[uint64]int),
		playerTotalRounds:         make(map[uint64]int),
		infernoNadeIndices:        make(map[int64]int),
		grenadeTrajectories:       make(map[int64][]TrajectoryPoint),
		activeDroppedEquipment:    make(map[int]activeDroppedEquipment),
		lastDefuseKitDropTick:     make(map[uint64]int),
		priorRoundDroppedEntities: make(map[int]struct{}),
	}

	var objects objectRecorder
	if mode == desktopParse {
		objects.bind(p)
	}

	var fires reviewFires
	if mode == browserReview || mode == reviewReference {
		fires = make(reviewFires)
		recorder.reviewFire(p)
		p.RegisterNetMessageHandler(func(m *msg.CMsgTEFireBullets) {
			if fires != nil {
				fires.observe(p.CurrentFrame(), p.GameState().Participants(), m)
				// Bound optional evidence in untrusted input. Never keep a truncated prefix.
				if len(fires) > 1<<16 {
					fires = nil
				}
			}
		})
	}

	p.RegisterEventHandler(func(e events.Kill) {
		recorder.recordKill(e, p)
	})
	p.RegisterEventHandler(func(e events.RoundStart) {
		recorder.recordRoundStart(p)
	})
	p.RegisterEventHandler(func(e events.RoundEnd) {
		recorder.recordRoundEnd(e, p)
	})
	p.RegisterEventHandler(func(e events.RoundFreezetimeEnd) {
		recorder.recordRoundFreezetimeEnd(p)
	})
	p.RegisterEventHandler(func(e events.GrenadeProjectileThrow) {
		recorder.recordGrenadeProjectileThrow(e)
	})
	p.RegisterEventHandler(func(e events.GrenadeProjectileDestroy) {
		recorder.recordNadeDestroyed(e, p)
	})
	p.RegisterEventHandler(func(e events.SmokeStart) {
		recorder.recordSmokeStart(e, p)
	})
	p.RegisterEventHandler(func(e events.SmokeExpired) {
		recorder.expireSmoke(e.GrenadeEntityID, p.CurrentFrame())
	})
	p.RegisterEventHandler(func(e events.InfernoStart) {
		recorder.recordInfernoStart(e, p)
	})
	p.RegisterEventHandler(func(e events.InfernoExpired) {
		recorder.recordInfernoExpired(e, p)
	})
	p.RegisterEventHandler(func(e events.FlashExplode) {
		recorder.recordFlashExplode(e, p)
	})
	p.RegisterEventHandler(func(e events.HeExplode) {
		recorder.recordHeExplode(e, p)
	})
	p.RegisterEventHandler(func(e events.DecoyStart) {
		recorder.recordDecoyStart(e, p)
	})
	p.RegisterEventHandler(func(e events.DecoyExpired) {
		recorder.recordDecoyExpired(e, p)
	})
	p.RegisterEventHandler(func(e events.PlayerFlashed) {
		recorder.recordPlayerFlashed(e, p)
	})
	p.RegisterEventHandler(func(e events.Footstep) {
		recorder.recordFootstep(e, p)
	})
	p.RegisterEventHandler(func(e events.PlayerJump) {
		recorder.recordPlayerJump(e, p)
	})
	p.RegisterEventHandler(func(e events.PlayerSound) {
		recorder.recordPlayerSound(e, p)
	})
	p.RegisterEventHandler(func(e events.WeaponFire) {
		recorder.recordWeaponFire(e, p)
	})
	p.RegisterEventHandler(func(e events.WeaponReload) {
		recorder.recordWeaponReload(e, p)
	})
	p.RegisterEventHandler(func(e events.ItemDrop) {
		recorder.recordItemDrop(e, p)
	})
	p.RegisterEventHandler(func(e events.GenericGameEvent) {
		recorder.recordGenericItemDrop(e, p)
	})
	p.RegisterEventHandler(func(e events.BombDropped) {
		recorder.recordBombDrop(e, p)
	})
	p.RegisterEventHandler(func(e events.BombPlantBegin) {
		recorder.recordBombPlantBegin(e, p)
	})
	p.RegisterEventHandler(func(e events.BombPlantAborted) {
		recorder.recordBombPlantAborted(e, p)
	})
	p.RegisterEventHandler(func(e events.BombPlanted) {
		recorder.recordBombPlanted(e, p)
	})
	p.RegisterEventHandler(func(e events.BombExplode) {
		recorder.recordBombExploded(e, p)
	})
	p.RegisterEventHandler(func(e events.BombDefuseStart) {
		recorder.recordBombDefuseStart(e, p)
	})
	p.RegisterEventHandler(func(e events.BombDefuseAborted) {
		recorder.recordBombDefuseAborted(e, p)
	})
	p.RegisterEventHandler(func(e events.BombDefused) {
		recorder.recordBombDefused(e, p)
	})
	p.RegisterEventHandler(func(e events.PlayerHurt) {
		recorder.recordPlayerHurt(e, p)
	})
	overLimit := false
	p.RegisterEventHandler(func(e events.FrameDone) {
		if bounded && (len(recorder.playerFrames) > 800000 || len(recorder.rounds) > 100 || p.CurrentFrame() > 750000) {
			overLimit = true
			p.Cancel()
			return
		}
		if mode == desktopParse || ((mode == browserReview || mode == reviewReference) && len(recorder.bombs) <= 2048) {
			recorder.captureDefuseClock(p)
		}
		recorder.recordFrameDone(p)
	})

	p.RegisterNetMessageHandler(func(m *msg.CSVCMsg_VoiceData) {
		if len(m.GetAudio().GetVoiceData()) > 0 {
			recorder.voicePackets++
		}
	})
	p.RegisterNetMessageHandler(func(msg *msg.CSVCMsg_ServerInfo) {
		if recorder.mapName != "" && msg.MapName != nil && recorder.mapName != msg.GetMapName() {
			objects.changedLevel = true
		}
		recorder.recordServerInfo(msg)
	})

	err := p.ParseToEnd()
	if overLimit {
		return nil, fmt.Errorf("browser limit")
	}
	if err != nil {
		return nil, fmt.Errorf("parse error: %w", err)
	}

	replay := recorder.buildReplayData(p)
	replay.reviewFires = fires
	replay.ObjectDeaths = objects.timeline(replay.Rounds)
	return replay, nil
}

type roundStats struct {
	kills   map[uint64]bool
	assists map[uint64]bool
	deaths  map[uint64]bool
	trades  map[uint64]bool
}

type killRecord struct {
	victimTeam common.Team
	tick       int
	killer     uint64
	victim     uint64
}

func isTradeKill(previous killRecord, currentVictim uint64, currentTick, tradeWindowTicks int, previousVictimIsTeammate bool) bool {
	return previous.killer == currentVictim &&
		currentTick >= previous.tick &&
		currentTick-previous.tick <= tradeWindowTicks &&
		previousVictimIsTeammate
}

type frameRecorder struct {
	mode         parseMode
	health       map[*common.Player]int
	pawns        map[*common.Player]healthPawn
	selfAssists  map[uint64]int
	postEnd      int
	board        map[uint64]*scoreboardRow
	bots         map[*common.Player]uint64
	participants map[uint64]PlayerInfo
	priorStats   map[uint64]*playerStatTracker
	roundPlayers map[uint64]bool

	voicePackets              int
	kills                     []KillEvent
	damageEvents              []DamageEvent
	shotEvents                []ShotEvent
	nades                     []NadeEvent
	flashes                   []FlashEvent
	noises                    []NoiseEvent
	bombs                     []BombEvent
	droppedEquipment          []DroppedEquipment
	rounds                    []RoundData
	currentRound              *RoundData
	playerFrames              []PlayerFrame
	playerStats               map[uint64]*playerStatTracker
	damageMap                 map[uint64]map[uint64]int
	lastFrames                map[uint64]PlayerFrame
	lastTick                  int
	mapName                   string
	serverName                string
	maxTick                   int
	infernoNadeIndices        map[int64]int
	smokeIndices              map[int]int
	smokeRoundStart           int
	grenadeTrajectories       map[int64][]TrajectoryPoint
	throws                    []ThrowEvidence
	utilityThrowIDs           map[int64]struct{}
	activeDroppedEquipment    map[int]activeDroppedEquipment
	activeDroppedDefuseKits   []int
	lastDefuseKitDropTick     map[uint64]int
	priorRoundDroppedEntities map[int]struct{}
	pendingEquipmentDrops     []pendingEquipmentDrop

	roundStats  map[int]*roundStats
	recentKills []killRecord

	playerRoundContributions map[uint64]int
	playerTotalRounds        map[uint64]int
	firstRoundKnifeOnlySeen  bool
	firstRoundNonKnifeSeen   bool
}

type activeDroppedEquipment struct {
	segmentIndex     int
	equipmentType    common.EquipmentType
	lastSeenTick     int
	dropSteamID      uint64
	noiseType        string
	noiseEmitted     bool
	lastMovementTick int
	lastX            float32
	lastY            float32
	lastZ            float32
}

type pendingEquipmentDrop struct {
	tick     int
	steamID  uint64
	category string
	x        float64
	y        float64
	z        float64
}

type damageAudit struct {
	Live, Capped, Post, UnknownLive, UnknownPost int
	PostAssists                                  int
}

type playerStatTracker struct {
	audit                   damageAudit
	kills                   int
	deaths                  int
	assists                 int
	totalDamage             int
	utilityDamage           int
	utilityDamageTaken      int
	utilityThrows           int
	utilityRoundsWithThrows int
	lastUtilityRound        int
	enemiesFlashed          int
	flashAssists            int
}

func (r *frameRecorder) recordServerInfo(msg *msg.CSVCMsg_ServerInfo) {
	if msg.MapName != nil {
		r.mapName = *msg.MapName
	}
	if msg.HostName != nil {
		r.serverName = *msg.HostName
	}
}

// Never join players by display name or by a reusable entity slot. Bots
// receive demo-local IDs outside Steam's range, scoped to their connection.
func (r *frameRecorder) playerID(player *common.Player) uint64 {
	if player == nil {
		return 0
	}
	if player.SteamID64 != 0 || !player.IsBot {
		return player.SteamID64
	}
	if r.bots == nil {
		r.bots = make(map[*common.Player]uint64)
	}
	if r.bots[player] == 0 {
		r.bots[player] = 1<<62 + uint64(len(r.bots))
	}
	return r.bots[player]
}

func opposingSides(a, b common.Team) bool {
	return (a == common.TeamTerrorists && b == common.TeamCounterTerrorists) || (b == common.TeamTerrorists && a == common.TeamCounterTerrorists)
}

// A recorded enemy flash assist can accompany a world/self death. It does
// not award a kill, and an assister must never be the killer or victim.
func (r *frameRecorder) validAssist(e events.Kill) bool {
	if e.Victim == nil || e.Assister == nil || r.playerID(e.Assister) == 0 ||
		!opposingSides(e.Assister.Team, e.Victim.Team) || r.playerID(e.Assister) == r.playerID(e.Victim) || r.playerID(e.Assister) == r.playerID(e.Killer) {
		return false
	}
	return (e.Killer != nil && r.playerID(e.Killer) != 0 && e.Killer.Team == e.Assister.Team) ||
		(e.AssistedFlash && (e.Killer == nil || r.playerID(e.Killer) == r.playerID(e.Victim)))
}

func (r *frameRecorder) recordKill(e events.Kill, p demoinfocs.Parser) {
	if e.Victim == nil || r.playerID(e.Victim) == 0 {
		return
	}
	if r.currentRound == nil {
		if r.postEnd > 0 && p.CurrentFrame() <= r.postEnd && r.validAssist(e) {
			r.ensureStats(r.playerID(e.Assister)).audit.PostAssists++
		}
		return
	}
	tick := p.CurrentFrame()
	if tick > r.maxTick {
		r.maxTick = tick
	}

	if e.Victim != nil && r.playerID(e.Victim) != 0 {
		for i := len(r.kills) - 1; i >= 0 && r.kills[i].Tick == tick; i-- {
			if r.kills[i].VictimSteamID == r.playerID(e.Victim) {
				return
			}
		}
	}
	kill := KillEvent{
		Tick:              tick,
		IsHeadshot:        e.IsHeadshot,
		AssistedByFlash:   e.AssistedFlash,
		AttackerBlind:     e.AttackerBlind,
		NoScope:           e.NoScope,
		ThroughSmoke:      e.ThroughSmoke,
		PenetratedObjects: e.PenetratedObjects,
	}

	roundNum := len(r.rounds) + 1
	if r.currentRound != nil {
		roundNum = r.currentRound.RoundNumber
	}

	if e.Killer != nil {
		kill.KillerSteamID = r.playerID(e.Killer)
		kill.KillerAirborne = e.Killer.IsAirborne()
		pos := e.Killer.Position()
		kill.KillerX = float32(pos.X)
		kill.KillerY = float32(pos.Y)
	}

	// Keep every death on the timeline, but only credit kills against opponents.
	enemyKill := e.Killer != nil && e.Victim != nil && opposingSides(e.Killer.Team, e.Victim.Team) && r.playerID(e.Killer) != 0
	if enemyKill {
		r.ensureStats(r.playerID(e.Killer)).kills++

		if _, ok := r.roundStats[roundNum]; !ok {
			r.roundStats[roundNum] = &roundStats{
				kills:   make(map[uint64]bool),
				assists: make(map[uint64]bool),
				deaths:  make(map[uint64]bool),
				trades:  make(map[uint64]bool),
			}
		}
		r.roundStats[roundNum].kills[r.playerID(e.Killer)] = true

		r.roundStats[roundNum].creditTradedDeaths(r.recentKills, kill.KillerSteamID,
			e.Killer.Team, r.playerID(e.Victim), tick, secondsToTicks(5.25, p))
	}

	if e.Victim != nil {
		kill.VictimSteamID = r.playerID(e.Victim)
		pos := e.Victim.Position()
		kill.VictimX = float32(pos.X)
		kill.VictimY = float32(pos.Y)
		// Defuse kits are player properties rather than world-equipment entities in
		// demoinfocs. Record the drop from the last completed frame during the kill
		// event so a round-ending death cannot close the round before FrameDone.
		if previous, ok := r.lastFrames[r.playerID(e.Victim)]; ok && previous.HasDefuseKit {
			previous.X = float32(pos.X)
			previous.Y = float32(pos.Y)
			previous.Z = float32(pos.Z)
			r.recordDroppedDefuseKit(tick, previous)
		}
		r.ensureStats(r.playerID(e.Victim)).deaths++

		if _, ok := r.roundStats[roundNum]; !ok {
			r.roundStats[roundNum] = &roundStats{
				kills:   make(map[uint64]bool),
				assists: make(map[uint64]bool),
				deaths:  make(map[uint64]bool),
				trades:  make(map[uint64]bool),
			}
		}
		r.roundStats[roundNum].deaths[r.playerID(e.Victim)] = true
	}

	if r.validAssist(e) {
		kill.AssisterSteamID = r.playerID(e.Assister)
		r.ensureStats(r.playerID(e.Assister)).assists++
		if e.AssistedFlash {
			r.ensureStats(r.playerID(e.Assister)).flashAssists++
		}
		if _, ok := r.roundStats[roundNum]; !ok {
			r.roundStats[roundNum] = &roundStats{
				kills:   make(map[uint64]bool),
				assists: make(map[uint64]bool),
				deaths:  make(map[uint64]bool),
				trades:  make(map[uint64]bool),
			}
		}
		r.roundStats[roundNum].assists[r.playerID(e.Assister)] = true
	}

	if e.Weapon != nil {
		kill.Weapon = e.Weapon.String()
		if r.isRecordingInitialRound() && e.Weapon.Type != common.EqKnife && e.Weapon.Type != common.EqWorld {
			r.markInitialRoundNonKnife()
		}
	}

	r.noteSelfAssist(e, tick)
	r.kills = append(r.kills, kill)

	// Track recent kills for trade detection
	if enemyKill {
		r.recentKills = append(r.recentKills, killRecord{
			tick:       tick,
			killer:     r.playerID(e.Killer),
			victim:     r.playerID(e.Victim),
			victimTeam: e.Victim.Team,
		})
		// Keep only the last 8 seconds of kills for trade detection
		cutoff := tick - secondsToTicks(8, p)
		keep := 0
		for i, kr := range r.recentKills {
			if kr.tick >= cutoff {
				keep = i
				break
			}
		}
		if keep > 0 {
			r.recentKills = r.recentKills[keep:]
		}
	}

	if enemyKill && r.currentRound != nil {
		r.currentRound.KillCount++
	}
}

// The T in KAST belongs to the fallen teammate, not the responder.
// Remember the team at death, even if the victim has since disconnected.
func (s *roundStats) creditTradedDeaths(recent []killRecord, responder uint64,
	team common.Team, victim uint64, tick, window int) {
	for _, prev := range recent {
		if prev.victim != responder && isTradeKill(prev, victim, tick, window, prev.victimTeam == team) {
			s.trades[prev.victim] = true
		}
	}
}

// Keep pre-round events for replay diagnostics, but never award match
// kills, damage or round contributions for events before the first start.
func (r *frameRecorder) resetPreMatchStats() {
	clear(r.playerStats)
	clear(r.roundStats)
	clear(r.damageMap)
	clear(r.utilityThrowIDs)
	r.throws = nil
}

func (r *frameRecorder) rollbackIncompleteRound() {
	if r.currentRound == nil {
		return
	}
	r.playerStats = r.priorStats
	delete(r.roundStats, r.currentRound.RoundNumber)
	r.currentRound = nil
}

func (r *frameRecorder) recordRoundStart(p demoinfocs.Parser) {
	r.rollbackIncompleteRound()
	r.health = nil
	r.pawns = nil
	r.selfAssists = nil
	r.postEnd = 0
	r.resetSmoke(p.CurrentFrame())
	if p.GameState().IsWarmupPeriod() {
		r.currentRound = nil
		return
	}
	tick := p.CurrentFrame()
	// Never derive velocity or trade state across a round reset/respawn.
	clear(r.lastFrames)
	r.recentKills = r.recentKills[:0]
	clear(r.lastDefuseKitDropTick)
	clear(r.grenadeTrajectories)
	r.rememberCurrentlyDroppedEquipment(p)
	r.closeDroppedEquipment(max(0, tick-1))
	r.closeDroppedDefuseKits(max(0, tick-1))
	if tick > r.maxTick {
		r.maxTick = tick
	}
	r.priorStats = make(map[uint64]*playerStatTracker)
	for id, stats := range r.playerStats {
		copyStats := *stats
		r.priorStats[id] = &copyStats
	}
	r.roundPlayers = make(map[uint64]bool)
	roundNum := len(r.rounds) + 1
	r.currentRound = &RoundData{
		RoundNumber: roundNum,
		StartTick:   tick,
	}
	if roundNum == 1 {
		r.resetPreMatchStats()
		r.firstRoundKnifeOnlySeen = false
		r.firstRoundNonKnifeSeen = false
		r.observeInitialRoundInventory(p)
	}
	if _, ok := r.roundStats[roundNum]; !ok {
		r.roundStats[roundNum] = &roundStats{
			kills:   make(map[uint64]bool),
			assists: make(map[uint64]bool),
			deaths:  make(map[uint64]bool),
			trades:  make(map[uint64]bool),
		}
	}
}

func participatedInRound(stats *roundStats, steamID uint64, aliveAtRoundEnd bool) bool {
	if aliveAtRoundEnd {
		return true
	}
	if stats == nil {
		return false
	}
	return stats.kills[steamID] || stats.assists[steamID] ||
		stats.trades[steamID] || stats.deaths[steamID]
}

func confirmedKnifeRound(round RoundData, kills []KillEvent) bool {
	if !round.KnifeOnly || round.RoundNumber != 1 {
		return false
	}
	for i := len(kills) - 1; i >= 0 && kills[i].Tick >= round.StartTick; i-- {
		if kills[i].Weapon == "Knife" {
			return true
		}
	}
	return false
}

func (r *frameRecorder) creditRound(id uint64, side int, stats *roundStats, alive bool) {
	contributed := stats.kills[id] || stats.assists[id] || stats.trades[id] || (alive && !stats.deaths[id])
	r.playerTotalRounds[id]++
	if contributed {
		r.playerRoundContributions[id]++
	}
	r.currentRound.Credits[id] = RoundCredit{Side: side, Contributed: contributed}
}

func (r *frameRecorder) recordRoundEnd(e events.RoundEnd, p demoinfocs.Parser) {
	if r.currentRound == nil {
		return
	}
	tick := p.CurrentFrame()
	if tick > r.maxTick {
		r.maxTick = tick
	}
	r.observeInitialRoundInventory(p)
	if r.isRecordingInitialRound() {
		r.currentRound.KnifeOnly = r.firstRoundKnifeOnlySeen && !r.firstRoundNonKnifeSeen
	}
	r.currentRound.KnifeOnly = confirmedKnifeRound(*r.currentRound, r.kills)
	if p.GameState().IsWarmupPeriod() || (e.Winner != common.TeamTerrorists && e.Winner != common.TeamCounterTerrorists) {
		r.rollbackIncompleteRound()
		return
	}
	if r.currentRound.KnifeOnly {
		r.currentRound = nil
		r.resetPreMatchStats()
		return
	}
	// Snapshot the controller scoreboard at the scoring event. Later world
	// deaths during disconnect must not change the final totals.
	previousBoard := r.board
	r.board = make(map[uint64]*scoreboardRow)
	for _, player := range p.GameState().Participants().All() {
		if player != nil {
			if row := readBoard(player, tick); row != nil {
				r.board[player.SteamID64] = row
			}
		}
	}
	r.currentRound.EndTick = tick + secondsToTicks(7, p)
	r.postEnd = r.currentRound.EndTick
	r.rememberCurrentlyDroppedEquipment(p)
	r.closeDroppedEquipment(r.currentRound.EndTick)
	r.closeDroppedDefuseKits(r.currentRound.EndTick)
	r.currentRound.WinnerTeam = int(e.Winner)
	r.currentRound.WinReason = roundEndReasonString(e.Reason)
	if r.currentRound.EndTick > r.maxTick {
		r.maxTick = r.currentRound.EndTick
	}
	r.currentRound.Credits = make(map[uint64]RoundCredit)

	// Compute KAST contributions for this round
	roundNum := r.currentRound.RoundNumber
	stats := r.roundStats[roundNum]
	if stats == nil {
		stats = &roundStats{
			kills:   make(map[uint64]bool),
			assists: make(map[uint64]bool),
			deaths:  make(map[uint64]bool),
			trades:  make(map[uint64]bool),
		}
		r.roundStats[roundNum] = stats
	}

	if !r.currentRound.KnifeOnly {
		r.confirmSelfAssists(previousBoard, stats)
		counted := make(map[uint64]bool)
		// Participants.All() may retain disconnected players. Count only players
		// with an observed round event or who are still alive at round end.
		for _, player := range p.GameState().Participants().All() {
			if player == nil || r.playerID(player) == 0 || counted[r.playerID(player)] || (int(player.Team) != 2 && int(player.Team) != 3) {
				continue
			}
			steamID := r.playerID(player)
			if !r.roundPlayers[steamID] && !participatedInRound(stats, steamID, player.IsAlive()) {
				continue
			}
			counted[steamID] = true
			r.creditRound(steamID, int(player.Team), stats, player.IsAlive())
		}
		for id := range r.roundPlayers {
			if !counted[id] {
				// A disconnected participant still counts, but has no confirmed outcome side.
				r.creditRound(id, 0, stats, false)
			}
		}
	}

	r.rounds = append(r.rounds, *r.currentRound)
	r.currentRound = nil
}

// A server restart can kill and respawn the entire roster during a long
// freeze. Discard those events only when a real freeze-end confirms the
// boundary. Demos missing that event retain their recorded combat.
func (r *frameRecorder) discardFreezeCombat() {
	start := r.currentRound.StartTick
	changed := false
	for len(r.kills) > 0 && r.kills[len(r.kills)-1].Tick >= start {
		r.kills = r.kills[:len(r.kills)-1]
		changed = true
	}
	for len(r.damageEvents) > 0 && r.damageEvents[len(r.damageEvents)-1].Tick >= start {
		r.damageEvents = r.damageEvents[:len(r.damageEvents)-1]
		changed = true
	}
	if !changed {
		return
	}
	clear(r.playerStats)
	if r.currentRound.RoundNumber > 1 {
		for id, stats := range r.priorStats {
			copyStats := *stats
			r.playerStats[id] = &copyStats
		}
	}
	delete(r.roundStats, r.currentRound.RoundNumber)
	r.recentKills = r.recentKills[:0]
	clear(r.damageMap)
}

func (r *frameRecorder) recordRoundFreezetimeEnd(p demoinfocs.Parser) {
	if r.currentRound == nil {
		return
	}
	// Servers may remove spawn pistols during the freeze period.
	if r.isRecordingInitialRound() {
		r.firstRoundNonKnifeSeen = false
		r.firstRoundKnifeOnlySeen = false
	}
	if r.currentRound.FreezetimeEndTick == 0 {
		r.discardFreezeCombat()
		// Freeze-only substitutes never entered a live round.
		clear(r.roundPlayers)
	}
	r.currentRound.FreezetimeEndTick = p.CurrentFrame()
	r.health = make(map[*common.Player]int)
	r.pawns = make(map[*common.Player]healthPawn)
	r.captureBuys(p)
}

func (r *frameRecorder) inventoryAt(player *common.Player, tick int, spent *int) PlayerBuy {
	buy := PlayerBuy{Tick: tick,
		SteamID: r.playerID(player), Name: player.Name, Team: int(player.Team),
		Money: player.Money(), Spent: spent, EquipmentValue: player.EquipmentValueCurrent(),
		Armor: player.Armor(), Helmet: player.HasHelmet(), DefuseKit: player.HasDefuseKit(),
		Weapons: make([]string, 0, 8),
	}
	for _, equipment := range player.Weapons() {
		if carriedItem(equipment) {
			buy.Weapons = append(buy.Weapons, equipment.String())
		}
	}
	buy.Weapons = completeFlashes(buy.Weapons, player.FlashbangCount())
	sort.Strings(buy.Weapons)
	return buy
}

// Inventory transfers and spawn weapons alone are not purchases. Use only a
// matching cash debit and increase of the round's spend counter in buy zone.
func (b *PlayerBuy) confirmsDebit(team, money, spent int) bool {
	last := b
	if b.AfterFreeze != nil {
		last = b.AfterFreeze
	}
	return b.Team == team && last.Spent != nil && *last.Spent >= 0 && money >= 0 &&
		last.Money > money && spent-*last.Spent == last.Money-money
}

func (r *frameRecorder) observeDebit(player *common.Player, id uint64, tick int) {
	rd := r.currentRound
	if rd.FreezetimeEndTick <= 0 || tick <= rd.FreezetimeEndTick || player.Entity == nil || !player.IsInBuyZone() {
		return
	}
	for i := range rd.PlayerBuys {
		b := &rd.PlayerBuys[i]
		if b.SteamID != id {
			continue
		}
		spent := player.MoneySpentThisRound()
		if b.confirmsDebit(int(player.Team), player.Money(), spent) {
			after := r.inventoryAt(player, tick, &spent)
			b.AfterFreeze = &after
		}
		return
	}
}

func (r *frameRecorder) captureBuys(p demoinfocs.Parser) {
	r.observeInitialRoundInventory(p)
	var tValue, ctValue, tPlayers, ctPlayers int
	seen := make(map[uint64]bool)
	r.currentRound.PlayerBuys = make([]PlayerBuy, 0, 10)
	for _, player := range p.GameState().Participants().All() {
		if player == nil || r.playerID(player) == 0 || !player.IsAlive() || seen[r.playerID(player)] {
			continue
		}
		// m_unFreezetimeEndEquipmentValue can still describe the previous
		// round on this frame. Read the pawn that owns this inventory now.
		value := player.EquipmentValueCurrent()
		var spent *int
		if player.Entity != nil {
			if v, ok := player.Entity.PropertyValue("m_pInGameMoneyServices.m_iCashSpentThisRound"); ok && v.Any != nil {
				amount := player.MoneySpentThisRound()
				spent = &amount
			}
		}
		seen[r.playerID(player)] = true
		team := int(player.Team)
		switch team {
		case 2:
			tValue += value
			tPlayers++
		case 3:
			ctValue += value
			ctPlayers++
		default:
			continue
		}
		r.roundPlayers[r.playerID(player)] = true
		if r.health != nil {
			if _, ok := r.health[player]; !ok && player.Health() > 0 {
				r.health[player] = player.Health()
				r.rememberPawn(player)
			}
		}
		buy := r.inventoryAt(player, p.CurrentFrame(), spent)
		r.currentRound.PlayerBuys = append(r.currentRound.PlayerBuys, buy)
	}
	if tPlayers > 0 && ctPlayers > 0 && tValue+ctValue > 0 {
		r.currentRound.TeamTEquipmentValue = tValue / tPlayers
		r.currentRound.TeamCTEquipmentValue = ctValue / ctPlayers
		r.currentRound.TeamTPlayers = tPlayers
		r.currentRound.TeamCTPlayers = ctPlayers
		r.currentRound.EconomyKnown = true
	}
}

func (r *frameRecorder) recordGrenadeProjectileThrow(e events.GrenadeProjectileThrow) {
	if r.currentRound == nil {
		return
	}
	proj := e.Projectile
	if proj == nil || proj.WeaponInstance == nil || proj.Thrower == nil {
		return
	}
	if r.utilityThrowIDs == nil {
		r.utilityThrowIDs = make(map[int64]struct{})
	}
	projectileID := proj.UniqueID()
	if _, seen := r.utilityThrowIDs[projectileID]; seen {
		return
	}
	r.utilityThrowIDs[projectileID] = struct{}{}
	stats := r.ensureStats(r.playerID(proj.Thrower))
	stats.utilityThrows++
	// demoinfocs records the initial trajectory sample immediately before dispatch.
	// Keep one overflow sentinel so the local view can reject a truncated stream.
	if len(r.throws) <= 4096 && len(proj.Trajectory) > 0 {
		sample := proj.Trajectory[0]
		v := sample.Position
		entry := ThrowEvidence{Tick: sample.FrameID, SteamID: r.playerID(proj.Thrower), Kind: nadeTypeString(proj.WeaponInstance.Type)}
		if v.X != 0 || v.Y != 0 || v.Z != 0 {
			entry.Position = &[3]float32{float32(v.X), float32(v.Y), float32(v.Z)}
		}
		r.throws = append(r.throws, entry)
	}
	if r.currentRound != nil && stats.lastUtilityRound != r.currentRound.RoundNumber {
		stats.utilityRoundsWithThrows++
		stats.lastUtilityRound = r.currentRound.RoundNumber
	}
}

func (r *frameRecorder) recordNadeDestroyed(e events.GrenadeProjectileDestroy, p demoinfocs.Parser) {
	proj := e.Projectile
	if proj == nil || proj.WeaponInstance == nil {
		return
	}
	if r.isRecordingInitialRound() {
		r.markInitialRoundNonKnife()
	}

	nadeType := nadeTypeString(proj.WeaponInstance.Type)
	// Projectiles already in flight at demo start can precede the model table.
	if nadeType == "unknown" && proj.Entity != nil && proj.Entity.ServerClass() != nil {
		nadeType = projectileClassType(proj.Entity.ServerClass().Name())
	}
	destroyTick := p.CurrentFrame()
	detTick := destroyTick
	fadeTick := getDestroyedProjectileFadeTick(nadeType, detTick, tickRateOrDefault(p))

	pos := proj.Position()
	trajectory := make([]TrajectoryPoint, 0, len(proj.Trajectory))

	for _, tp := range proj.Trajectory {
		trajectory = append(trajectory, TrajectoryPoint{
			Tick: tp.Tick,
			X:    float32(tp.Position.X),
			Y:    float32(tp.Position.Y),
			Z:    float32(tp.Position.Z),
		})
	}
	trajectory3D := append([]TrajectoryPoint(nil), r.grenadeTrajectories[proj.UniqueID()]...)
	delete(r.grenadeTrajectories, proj.UniqueID())
	trajectory3D = append(trajectory3D, TrajectoryPoint{
		Tick: destroyTick,
		X:    float32(pos.X),
		Y:    float32(pos.Y),
		Z:    float32(pos.Z),
	})
	trajectory3D = normalizeTrajectory(trajectory3D)
	if len(trajectory3D) < 2 {
		trajectory3D = append([]TrajectoryPoint(nil), trajectory...)
	}

	if nadeType == "decoy" {
		landingTick := inferStationaryEndpointStartTick(trajectory, destroyTick)
		if destroyTick-landingTick > secondsToTicks(4, p) {
			detTick = landingTick
			fadeTick = destroyTick
		}
	}

	nade := NadeEvent{
		Tick:           detTick,
		NadeType:       nadeType,
		DetonationTick: detTick,
		FadeTick:       fadeTick,
		EndX:           float32(pos.X),
		EndY:           float32(pos.Y),
		EndZ:           float32(pos.Z),
		Trajectory:     trajectory,
		Trajectory3D:   trajectory3D,
		EffectRadius:   nadeRadius(nadeType),
	}

	// Destruction ends tracking of a projectile, not a second detonation.
	if nadeType == "smoke" {
		nade.FadeTick = detTick
		nade.EffectRadius = 0
	}
	if proj.Thrower != nil {
		nade.ThrowerSteamID = r.playerID(proj.Thrower)
		nade.ThrowerTeam = int(proj.Thrower.Team)
	}

	if len(nade.Trajectory) > 0 {
		nade.StartX = nade.Trajectory[0].X
		nade.StartY = nade.Trajectory[0].Y
		nade.StartZ = nade.Trajectory[0].Z
	}

	r.nades = append(r.nades, nade)
}

func (r *frameRecorder) recordSmokeStart(e events.SmokeStart, p demoinfocs.Parser) {
	tick := p.CurrentFrame()
	if tick > r.maxTick {
		r.maxTick = tick
	}
	nade := NadeEvent{
		Tick:           tick,
		NadeType:       "smoke",
		DetonationTick: tick,
		FadeTick:       tick + secondsToTicks(18, p),
		SmokeEndSource: "estimate",
		EndX:           float32(e.Position.X),
		EndY:           float32(e.Position.Y),
		EndZ:           float32(e.Position.Z),
		EffectRadius:   200,
	}
	if e.Thrower != nil {
		nade.ThrowerSteamID = r.playerID(e.Thrower)
		nade.ThrowerTeam = int(e.Thrower.Team)
	}
	r.addSmoke(e.GrenadeEntityID, nade)
}

func (r *frameRecorder) addSmoke(id int, nade NadeEvent) {
	if id > 0 {
		if r.smokeIndices == nil {
			r.smokeIndices = make(map[int]int)
		}
		r.smokeIndices[id] = len(r.nades)
	}
	r.nades = append(r.nades, nade)
}

func (r *frameRecorder) expireSmoke(id, tick int) {
	index, ok := r.smokeIndices[id]
	if !ok || tick <= r.nades[index].DetonationTick {
		return
	}
	r.nades[index].FadeTick = tick
	r.nades[index].SmokeEndSource = "expired"
	delete(r.smokeIndices, id)
}

func (r *frameRecorder) resetSmoke(tick int) {
	for i := r.smokeRoundStart; i < len(r.nades); i++ {
		n := &r.nades[i]
		if n.SmokeEndSource == "estimate" && n.FadeTick > tick {
			n.FadeTick = max(n.DetonationTick, tick)
			n.SmokeEndSource = "round_reset"
		}
	}
	r.smokeRoundStart = len(r.nades)
	clear(r.smokeIndices)
}

func (r *frameRecorder) recordInfernoStart(e events.InfernoStart, p demoinfocs.Parser) {
	if e.Inferno == nil {
		return
	}

	tick := p.CurrentFrame()
	if tick > r.maxTick {
		r.maxTick = tick
	}

	position := e.Inferno.Entity.Position()
	nade := NadeEvent{
		Tick:           tick,
		NadeType:       "molotov",
		DetonationTick: tick,
		FadeTick:       getNadeFadeTick("molotov", tick, tickRateOrDefault(p)),
		EndX:           float32(position.X),
		EndY:           float32(position.Y),
		EndZ:           float32(position.Z),
		EffectRadius:   nadeRadius("molotov"),
	}
	if thrower := e.Inferno.Thrower(); thrower != nil {
		nade.ThrowerSteamID = r.playerID(thrower)
		nade.ThrowerTeam = int(thrower.Team)
	}

	if r.infernoNadeIndices == nil {
		r.infernoNadeIndices = make(map[int64]int)
	}
	r.infernoNadeIndices[e.Inferno.UniqueID()] = len(r.nades)
	r.nades = append(r.nades, nade)
}

func (r *frameRecorder) recordInfernoExpired(e events.InfernoExpired, p demoinfocs.Parser) {
	if e.Inferno == nil {
		return
	}

	tick := p.CurrentFrame()
	if tick > r.maxTick {
		r.maxTick = tick
	}
	updateInfernoFadeTick(r.nades, r.infernoNadeIndices, e.Inferno.UniqueID(), tick)
}

func updateInfernoFadeTick(nades []NadeEvent, indices map[int64]int, infernoID int64, fadeTick int) bool {
	index, ok := indices[infernoID]
	if !ok || index < 0 || index >= len(nades) {
		return false
	}

	nades[index].FadeTick = max(nades[index].DetonationTick, fadeTick)
	delete(indices, infernoID)
	return true
}

func (r *frameRecorder) recordFlashExplode(e events.FlashExplode, p demoinfocs.Parser) {
	tick := p.CurrentFrame()
	if tick > r.maxTick {
		r.maxTick = tick
	}
	nade := NadeEvent{
		Tick:           tick,
		NadeType:       "flashbang",
		DetonationTick: tick,
		FadeTick:       tick + 3,
		EndX:           float32(e.Position.X),
		EndY:           float32(e.Position.Y),
		EndZ:           float32(e.Position.Z),
		EffectRadius:   400,
	}
	if e.Thrower != nil {
		nade.ThrowerSteamID = r.playerID(e.Thrower)
		nade.ThrowerTeam = int(e.Thrower.Team)
	}
	r.nades = append(r.nades, nade)
}

func (r *frameRecorder) recordHeExplode(e events.HeExplode, p demoinfocs.Parser) {
	tick := p.CurrentFrame()
	if tick > r.maxTick {
		r.maxTick = tick
	}
	nade := NadeEvent{
		Tick:           tick,
		NadeType:       "hegrenade",
		DetonationTick: tick,
		FadeTick:       tick + 5,
		EndX:           float32(e.Position.X),
		EndY:           float32(e.Position.Y),
		EndZ:           float32(e.Position.Z),
		EffectRadius:   250,
	}
	if e.Thrower != nil {
		nade.ThrowerSteamID = r.playerID(e.Thrower)
		nade.ThrowerTeam = int(e.Thrower.Team)
	}
	r.nades = append(r.nades, nade)
}

func (r *frameRecorder) recordDecoyStart(e events.DecoyStart, p demoinfocs.Parser) {
	if r.isRecordingInitialRound() {
		r.markInitialRoundNonKnife()
	}

	tick := p.CurrentFrame()
	if tick > r.maxTick {
		r.maxTick = tick
	}
	nade := NadeEvent{
		Tick:           tick,
		NadeType:       "decoy",
		DetonationTick: tick,
		FadeTick:       tick + secondsToTicks(15, p),
		EndX:           float32(e.Position.X),
		EndY:           float32(e.Position.Y),
		EndZ:           float32(e.Position.Z),
		EffectRadius:   nadeRadius("decoy"),
	}
	if e.Thrower != nil {
		nade.ThrowerSteamID = r.playerID(e.Thrower)
		nade.ThrowerTeam = int(e.Thrower.Team)
	}
	r.nades = append(r.nades, nade)
}

func (r *frameRecorder) recordDecoyExpired(e events.DecoyExpired, p demoinfocs.Parser) {
	tick := p.CurrentFrame()
	if tick > r.maxTick {
		r.maxTick = tick
	}

	throwerSteamID := uint64(0)
	throwerTeam := 0
	if e.Thrower != nil {
		throwerSteamID = r.playerID(e.Thrower)
		throwerTeam = int(e.Thrower.Team)
	}

	for i := len(r.nades) - 1; i >= 0; i-- {
		nade := &r.nades[i]
		if nade.NadeType != "decoy" || len(nade.Trajectory) > 0 {
			continue
		}
		if throwerSteamID != 0 && nade.ThrowerSteamID != 0 && nade.ThrowerSteamID != throwerSteamID {
			continue
		}
		if tick < nade.DetonationTick || tick-nade.DetonationTick > secondsToTicks(20, p) {
			continue
		}

		nade.FadeTick = tick
		nade.EndX = float32(e.Position.X)
		nade.EndY = float32(e.Position.Y)
		nade.EndZ = float32(e.Position.Z)
		return
	}

	startTick := tick - secondsToTicks(15, p)
	if startTick < 0 {
		startTick = 0
	}
	nade := NadeEvent{
		Tick:           startTick,
		ThrowerSteamID: throwerSteamID,
		ThrowerTeam:    throwerTeam,
		NadeType:       "decoy",
		DetonationTick: startTick,
		FadeTick:       tick,
		EndX:           float32(e.Position.X),
		EndY:           float32(e.Position.Y),
		EndZ:           float32(e.Position.Z),
		EffectRadius:   nadeRadius("decoy"),
	}
	r.nades = append(r.nades, nade)
}

func (r *frameRecorder) recordPlayerFlashed(e events.PlayerFlashed, p demoinfocs.Parser) {
	if r.currentRound == nil {
		return
	}
	if e.Player == nil {
		return
	}

	tick := p.CurrentFrame()
	if tick > r.maxTick {
		r.maxTick = tick
	}

	durationSeconds := float32(e.FlashDuration().Seconds())
	if durationSeconds <= 0 && e.Player.FlashDuration > 0 {
		durationSeconds = e.Player.FlashDuration
	}
	if durationSeconds <= 0 {
		return
	}

	attackerSteamID := uint64(0)
	if e.Attacker != nil {
		attackerSteamID = r.playerID(e.Attacker)
	}

	maxAlpha := float32(0)
	if pawn := e.Player.PlayerPawnEntity(); pawn != nil {
		if value, ok := pawn.PropertyValue("m_flFlashMaxAlpha"); ok {
			maxAlpha = value.Float()
		}
	}

	if e.Attacker != nil && e.Attacker.Team != e.Player.Team {
		r.ensureStats(r.playerID(e.Attacker)).enemiesFlashed++
	}
	r.flashes = append(r.flashes, FlashEvent{
		Tick:            tick,
		PlayerSteamID:   r.playerID(e.Player),
		AttackerSteamID: attackerSteamID,
		DurationSeconds: durationSeconds,
		EndTick:         tick + secondsToTicks(float64(durationSeconds), p),
		MaxAlpha:        maxAlpha,
	})
}

func (r *frameRecorder) recordFootstep(e events.Footstep, p demoinfocs.Parser) {
	if e.Player == nil || !e.Player.IsAlive() {
		return
	}

	tick := p.CurrentFrame()
	pos := e.Player.Position()
	r.recordNoise(tick, secondsToTicks(0.28, p), r.playerID(e.Player), pos.X, pos.Y, pos.Z, 450, "footstep")
}

func (r *frameRecorder) recordPlayerJump(e events.PlayerJump, p demoinfocs.Parser) {
	if e.Player == nil || !e.Player.IsAlive() {
		return
	}

	tick := p.CurrentFrame()
	pos := e.Player.Position()
	r.recordNoise(tick, secondsToTicks(0.32, p), r.playerID(e.Player), pos.X, pos.Y, pos.Z, 520, "jump")
}

func (r *frameRecorder) recordPlayerSound(e events.PlayerSound, p demoinfocs.Parser) {
	if e.Player == nil || !e.Player.IsAlive() || e.Radius <= 0 {
		return
	}

	tick := p.CurrentFrame()
	durationTicks := durationToTicks(e.Duration, p)
	if durationTicks <= 0 {
		durationTicks = 24
	}

	pos := e.Player.Position()
	r.recordNoise(tick, durationTicks, r.playerID(e.Player), pos.X, pos.Y, pos.Z, e.Radius, "running")
}

func (r *frameRecorder) recordWeaponFire(e events.WeaponFire, p demoinfocs.Parser) {
	if e.Weapon != nil && e.Weapon.Type != common.EqKnife && r.isRecordingInitialRound() {
		r.markInitialRoundNonKnife()
	}
	if e.Shooter == nil || !e.Shooter.IsAlive() || e.Weapon == nil || !isShootingWeapon(e.Weapon) {
		return
	}

	tick := p.CurrentFrame()
	pos := e.Shooter.Position()
	shot := ShotEvent{Tick: tick, PlayerSteamID: r.playerID(e.Shooter), Weapon: e.Weapon.String(),
		X: float32(pos.X), Y: float32(pos.Y), Z: float32(pos.Z),
		Yaw: e.Shooter.ViewDirectionX(), Pitch: e.Shooter.ViewDirectionY()}
	if eyePos, ok := e.Shooter.PositionEyes(); ok {
		shot.EyeX, shot.EyeY, shot.EyeZ = float32(eyePos.X), float32(eyePos.Y), float32(eyePos.Z)
		shot.HasEyePosition = true
	}
	if (r.mode == browserReview || r.mode == reviewReference) && e.Weapon.Type == common.EqGlock && e.Weapon.Entity != nil {
		value, ok := e.Weapon.Entity.PropertyValue("m_bBurstMode")
		shot.glockSingle = ok && value.Any == false
	}
	r.shotEvents = append(r.shotEvents, shot)
	r.recordNoise(tick, secondsToTicks(0.35, p), r.playerID(e.Shooter), pos.X, pos.Y, pos.Z, 900, "shooting")
}

func (r *frameRecorder) recordWeaponReload(e events.WeaponReload, p demoinfocs.Parser) {
	if e.Player == nil || !e.Player.IsAlive() {
		return
	}

	tick := p.CurrentFrame()
	pos := e.Player.Position()
	r.recordNoise(tick, secondsToTicks(0.45, p), r.playerID(e.Player), pos.X, pos.Y, pos.Z, 900, "weapon_reload")
}

func (r *frameRecorder) recordItemDrop(e events.ItemDrop, p demoinfocs.Parser) {
	if e.Player == nil {
		return
	}

	category := ""
	if e.Weapon != nil {
		var supported bool
		category, supported = droppedEquipmentCategory(e.Weapon)
		if !supported {
			return
		}
	}
	r.queueEquipmentDrop(e.Player, category, p)
}

func (r *frameRecorder) recordBombDrop(e events.BombDropped, p demoinfocs.Parser) {
	if e.Player == nil {
		return
	}
	r.queueEquipmentDrop(e.Player, "c4", p)
}

func (r *frameRecorder) recordGenericItemDrop(e events.GenericGameEvent, p demoinfocs.Parser) {
	if e.Name != "item_remove" {
		return
	}
	item, hasItem := e.Data["item"]
	userID, hasUserID := e.Data["userid"]
	if !hasItem || !hasUserID {
		return
	}

	equipment := common.NewEquipment(common.MapEquipment(item.GetValString()))
	category, supported := droppedEquipmentCategory(equipment)
	if !supported {
		return
	}

	playerUserID := int(userID.GetValShort())
	for _, player := range p.GameState().Participants().All() {
		if player != nil && player.UserID == playerUserID {
			r.queueEquipmentDrop(player, category, p)
			return
		}
	}
}

func (r *frameRecorder) queueEquipmentDrop(player *common.Player, category string, p demoinfocs.Parser) {
	tick := p.CurrentFrame()
	pos := player.Position()
	for i := len(r.pendingEquipmentDrops) - 1; i >= 0; i-- {
		drop := &r.pendingEquipmentDrops[i]
		if drop.tick < tick {
			break
		}
		if drop.tick == tick && drop.steamID == r.playerID(player) {
			if drop.category == "" {
				drop.category = category
			}
			return
		}
	}
	r.pendingEquipmentDrops = append(r.pendingEquipmentDrops, pendingEquipmentDrop{
		tick: tick, steamID: r.playerID(player), category: category,
		x: pos.X, y: pos.Y, z: pos.Z,
	})
}

func (r *frameRecorder) recordNoise(tick int, durationTicks int, steamID uint64, x, y, z float64, radius int, noiseType string) {
	if steamID == 0 || radius <= 0 {
		return
	}
	if durationTicks <= 0 {
		durationTicks = 1
	}
	if tick > r.maxTick {
		r.maxTick = tick
	}
	endTick := tick + durationTicks
	if endTick > r.maxTick {
		r.maxTick = endTick
	}

	for i := len(r.noises) - 1; i >= 0; i-- {
		existing := &r.noises[i]
		if existing.Tick != tick || existing.SteamID != steamID || existing.NoiseType != noiseType {
			if existing.Tick < tick {
				break
			}
			continue
		}
		if float32(radius) > existing.Radius {
			existing.Radius = float32(radius)
		}
		if endTick > existing.EndTick {
			existing.EndTick = endTick
		}
		existing.X = float32(x)
		existing.Y = float32(y)
		existing.Z = float32(z)
		return
	}

	r.noises = append(r.noises, NoiseEvent{
		Tick:      tick,
		EndTick:   endTick,
		SteamID:   steamID,
		X:         float32(x),
		Y:         float32(y),
		Z:         float32(z),
		Radius:    float32(radius),
		NoiseType: noiseType,
	})
}

func (r *frameRecorder) recordBombPlanted(e events.BombPlanted, p demoinfocs.Parser) {
	r.recordBombEvent("planted", e.Player, e.Site, false, p)
}

func (r *frameRecorder) recordBombPlantBegin(e events.BombPlantBegin, p demoinfocs.Parser) {
	r.recordBombEvent("plant_begin", e.Player, e.Site, false, p)
}

func (r *frameRecorder) recordBombPlantAborted(e events.BombPlantAborted, p demoinfocs.Parser) {
	r.recordBombEvent("plant_aborted", e.Player, events.BomsiteUnknown, false, p)
}

func (r *frameRecorder) recordBombExploded(e events.BombExplode, p demoinfocs.Parser) {
	r.recordBombEvent("exploded", e.Player, e.Site, false, p)
}

func (r *frameRecorder) recordBombDefuseStart(e events.BombDefuseStart, p demoinfocs.Parser) {
	r.recordBombEvent("defuse_start", e.Player, events.BomsiteUnknown, e.HasKit, p)
}

func (r *frameRecorder) recordBombDefuseAborted(e events.BombDefuseAborted, p demoinfocs.Parser) {
	r.recordBombEvent("defuse_aborted", e.Player, events.BomsiteUnknown, false, p)
}

func (r *frameRecorder) recordBombDefused(e events.BombDefused, p demoinfocs.Parser) {
	r.recordBombEvent("defused", e.Player, e.Site, false, p)
}

func (r *frameRecorder) recordBombEvent(eventType string, player *common.Player, site events.Bombsite, hasKit bool, p demoinfocs.Parser) {
	tick := p.CurrentFrame()
	if tick > r.maxTick {
		r.maxTick = tick
	}
	if r.isRecordingInitialRound() {
		r.markInitialRoundNonKnife()
	}

	playerSteamID := uint64(0)
	var x, y, z float32
	if player != nil {
		playerSteamID = r.playerID(player)
		position := player.Position()
		x = float32(position.X)
		y = float32(position.Y)
		z = float32(position.Z)
	}

	r.bombs = append(r.bombs, BombEvent{
		Tick:          tick,
		EventType:     eventType,
		PlayerSteamID: playerSteamID,
		Site:          bombsiteString(site),
		HasKit:        hasKit,
		X:             x,
		Y:             y,
		Z:             z,
	})
}

// dmg_health is an integer event field. Successive remaining-HP readings
// can differ by one more point. Do not assign arbitrary gaps to this hit.
func (r *frameRecorder) observeHurt(e events.PlayerHurt) (int, *int) {
	if r.health == nil || e.Player == nil {
		return e.HealthDamageTaken, nil
	}
	owner := r.healthOwner(e.Player)
	before, known := r.health[owner]
	r.health[owner] = e.Health // include world, self and friendly hits
	loss := before - e.Health
	if !known || before <= 0 || e.Health < 0 || e.HealthDamage < 0 || loss <= 0 ||
		loss < min(before, e.HealthDamage) || loss > e.HealthDamage+1 {
		return e.HealthDamageTaken, nil
	}
	return loss, &before
}

func (r *frameRecorder) recordPlayerHurt(e events.PlayerHurt, p demoinfocs.Parser) {
	if r.isRecordingInitialRound() && e.Weapon != nil && e.Weapon.Type != common.EqKnife && e.Weapon.Type != common.EqWorld {
		r.markInitialRoundNonKnife()
	}
	taken, before := r.observeHurt(e)
	if e.Attacker == nil || e.Player == nil {
		if e.Attacker == nil && e.Player != nil && e.HealthDamage > 0 && isFallDamage(e) {
			pos := e.Player.Position()
			r.recordNoise(p.CurrentFrame(), secondsToTicks(0.38, p), r.playerID(e.Player), pos.X, pos.Y, pos.Z, 650, "falling")
		}
		return
	}
	if r.playerID(e.Attacker) == 0 || r.playerID(e.Player) == 0 || taken <= 0 {
		return
	}
	if r.currentRound == nil {
		// Post-score damage is separate from combat, assists and utility.
		if r.postEnd > 0 && p.CurrentFrame() <= r.postEnd && opposingSides(e.Attacker.Team, e.Player.Team) {
			a := &r.ensureStats(r.playerID(e.Attacker)).audit
			if before != nil {
				a.Post += taken
			} else {
				a.UnknownPost++
			}
		}
		return
	}
	// Same-tick shotgun pellets have different remaining HP.
	for i := len(r.damageEvents) - 1; i >= 0 && r.damageEvents[i].Tick == p.CurrentFrame(); i-- {
		prev := r.damageEvents[i]
		if prev.VictimSteamID == r.playerID(e.Player) && prev.HealthAfter == e.Health {
			return
		}
	}
	if r.damageMap[r.playerID(e.Attacker)] == nil {
		r.damageMap[r.playerID(e.Attacker)] = make(map[uint64]int)
	}
	weapon := ""
	if e.Weapon != nil {
		weapon = e.Weapon.String()
	}
	r.damageEvents = append(r.damageEvents, DamageEvent{
		Tick: p.CurrentFrame(), AttackerSteamID: r.playerID(e.Attacker),
		VictimSteamID: r.playerID(e.Player), Weapon: weapon,
		DamageHealth: e.HealthDamage, DamageHealthTaken: taken, HealthBefore: before, ReportedTaken: e.HealthDamageTaken,
		DamageArmor: e.ArmorDamage, HealthAfter: e.Health, AttackerTeam: int(e.Attacker.Team), VictimTeam: int(e.Player.Team),
	})
	r.damageMap[r.playerID(e.Attacker)][r.playerID(e.Player)] += taken
	stats := r.ensureStats(r.playerID(e.Attacker))
	// ADR and utility damage are enemy-impact metrics; friendly fire is retained
	// in the raw damage event stream but excluded from these aggregates.
	if opposingSides(e.Attacker.Team, e.Player.Team) {
		stats.totalDamage += taken
		stats.audit.Capped += e.HealthDamageTaken
		if before == nil {
			stats.audit.UnknownLive++
		} else {
			stats.audit.Live += taken
		}
		if e.Weapon != nil && (e.Weapon.Type == common.EqHE ||
			e.Weapon.Type == common.EqMolotov || e.Weapon.Type == common.EqIncendiary) {
			stats.utilityDamage += taken
			r.ensureStats(r.playerID(e.Player)).utilityDamageTaken += taken
		}
	}
}

func (r *frameRecorder) recordFrameDone(p demoinfocs.Parser) {
	tick := p.CurrentFrame()
	if tick == r.lastTick {
		return
	}
	r.lastTick = tick
	// Read one coherent snapshot after the freeze-end frame's entity updates.
	if r.currentRound != nil && tick > 0 && tick == r.currentRound.FreezetimeEndTick {
		r.captureBuys(p)
	}
	if tick > r.maxTick {
		r.maxTick = tick
	}
	// Discrete game events are handled by event callbacks at their exact ticks.
	// Polling the complete world entity lists on every tick is expensive and
	// adds little visual value: player and world snapshots share a 16 Hz cadence.
	// The renderer interpolates between these timestamped samples.
	sampleInterval := playerFrameSampleIntervalForRate(tickRateOrDefault(p))
	if tick%sampleInterval != 0 {
		return
	}

	r.observeInitialRoundInventory(p)
	r.recordDroppedEquipment(p, tick)
	r.recordGrenadeProjectiles(p, tick)
	r.extendDroppedDefuseKits(tick)

	defuseKitDrops := make([]PlayerFrame, 0)
	defuseKitPickups := make([]PlayerFrame, 0)

	participants := p.GameState().Participants().All()
	for _, player := range participants {
		id := r.playerID(player)
		if id == 0 || (player.Team != common.TeamTerrorists && player.Team != common.TeamCounterTerrorists) {
			continue
		}
		alive := player.IsAlive()
		if r.currentRound != nil && alive {
			r.observeDebit(player, id, tick)
			if r.participants == nil {
				r.participants = make(map[uint64]PlayerInfo)
			}
			r.participants[id] = PlayerInfo{SteamID: id, Name: player.Name, Team: int(player.Team)}
			r.roundPlayers[id] = true
		}
		pos := player.Position()
		frame := PlayerFrame{
			Tick:         tick,
			SteamID:      id,
			X:            float32(pos.X),
			Y:            float32(pos.Y),
			Z:            float32(pos.Z),
			Yaw:          player.ViewDirectionX(),
			Pitch:        player.ViewDirectionY(),
			Health:       player.Health(),
			Armor:        player.Armor(),
			IsAlive:      alive,
			IsReloading:  player.IsReloading,
			IsDucking:    player.IsDucking(),
			OnGround:     player.Flags().OnGround(),
			Team:         int(player.Team),
			HasDefuseKit: player.HasDefuseKit(),
			Money:        player.Money(),
		}
		// Network spotting is not a ray trace. Preserve nil when the mask is
		// unavailable so a missing sample cannot end a contact.
		if r.mode != browserReview && frame.IsAlive {
			frame.FlashActive = player.IsBlinded()
			if pawn := player.PlayerPawnEntity(); pawn != nil {
				var masks [2]uint64
				var known [2]bool
				for i, key := range []string{"m_bSpottedByMask.0000", "m_bSpottedByMask.0001"} {
					if v, ok := pawn.PropertyValue(key); ok {
						masks[i], known[i] = v.Any.(uint64)
					}
				}
				if known[0] {
					frame.SpottedBy = []uint64{}
					for _, observer := range participants {
						if observer == nil || observer.Team == player.Team || !observer.IsAlive() {
							continue
						}
						slot := observer.EntityID - 1
						if slot < 0 || slot >= 64 || !known[slot/32] {
							frame.SpottedBy = nil
							break
						}
						if masks[slot/32]&(uint64(1)<<uint(slot%32)) != 0 {
							if id := r.playerID(observer); id != 0 {
								frame.SpottedBy = append(frame.SpottedBy, id)
							}
						}
					}
				}
			}
		}
		if eyePos, ok := player.PositionEyes(); ok {
			frame.EyeX = float32(eyePos.X)
			frame.EyeY = float32(eyePos.Y)
			frame.EyeZ = float32(eyePos.Z)
			frame.HasEyePosition = true
		}
		previous, hasPrevious := r.lastFrames[id]
		if hasPrevious && tick > previous.Tick {
			seconds := float32(tick-previous.Tick) / float32(tickRateOrDefault(p))
			if seconds > 0 {
				frame.VelocityX = (frame.X - previous.X) / seconds
				frame.VelocityY = (frame.Y - previous.Y) / seconds
				frame.VelocityZ = (frame.Z - previous.Z) / seconds
				frame.HasVelocity = true
			}
		}
		if wep := player.ActiveWeapon(); wep != nil {
			frame.Weapon = wep.String()
			if wep.Entity != nil {
				if v, ok := wep.Entity.PropertyValue("m_bInReload"); ok {
					if reloading, valid := v.Any.(bool); valid {
						frame.IsReloading = reloading
					}
				}
				if isShootingWeapon(wep) {
					if v, ok := wep.Entity.PropertyValue("m_iClip1"); ok {
						if count, valid := v.Any.(uint32); valid && count <= 1000 {
							ammo := int32(count)
							frame.Magazine = &ammo
						}
					}
					for _, field := range []string{"m_pReserveAmmo.0000", "m_iPrimaryReserveAmmoCount"} {
						if v, ok := wep.Entity.PropertyValue(field); ok {
							if count, valid := v.Any.(int32); valid && count >= 0 {
								frame.Reserve = &count
								break
							}
						}
					}
				}
				if player.IsScoped() {
					frame.ZoomLevel = 1
					if v, ok := wep.Entity.PropertyValue("m_zoomLevel"); ok {
						if level, valid := v.Any.(int32); valid && level == 2 {
							frame.ZoomLevel = 2
						}
					}
				}
			}
		}
		r.recordLoadout(player, &frame)
		if hasPrevious {
			if defuseKitWasDropped(previous, frame) {
				defuseKitDrops = append(defuseKitDrops, frame)
			} else if defuseKitWasPickedUp(previous, frame) {
				defuseKitPickups = append(defuseKitPickups, frame)
			}
		}
		r.playerFrames = append(r.playerFrames, frame)
		r.lastFrames[id] = frame
	}

	for _, frame := range defuseKitDrops {
		r.recordDroppedDefuseKit(tick, frame)
	}
	for _, frame := range defuseKitPickups {
		r.pickUpDroppedDefuseKit(tick, frame)
	}
}

func (r *frameRecorder) recordLoadout(player *common.Player, frame *PlayerFrame) {
	// C4 is part of Clean. Read the same inventory as Weapons() without
	// constructing and sorting a per-frame loadout that Clean discards.
	if r.mode == browserReview {
		for _, item := range player.Inventory {
			if item != nil && item.Type == common.EqBomb {
				frame.HasBomb = true
				break
			}
		}
		return
	}
	hasHelmet := player.HasHelmet()
	for _, equipment := range player.Weapons() {
		if equipment == nil {
			continue
		}
		if equipment.Type == common.EqBomb {
			frame.HasBomb = true
		}
		if equipment.Type == common.EqHelmet {
			hasHelmet = true
		}
		// Keep the full carried loadout, not just grenades: the 3D HUD uses
		// this list for primary/secondary weapons and utility icons.
		if carriedItem(equipment) {
			frame.Utilities = append(frame.Utilities, equipment.String())
		}
	}
	if frame.Armor > 0 {
		if hasHelmet {
			frame.Utilities = append(frame.Utilities, "Kevlar + Helmet")
		} else {
			frame.Utilities = append(frame.Utilities, "Kevlar Vest")
		}
	}
	frame.Utilities = completeFlashes(frame.Utilities, player.FlashbangCount())
	sort.Strings(frame.Utilities)
}

func (r *frameRecorder) recordGrenadeProjectiles(p demoinfocs.Parser, tick int) {
	for _, projectile := range p.GameState().GrenadeProjectiles() {
		if projectile == nil {
			continue
		}
		position := projectile.Position()
		point := TrajectoryPoint{
			Tick: tick,
			X:    float32(position.X),
			Y:    float32(position.Y),
			Z:    float32(position.Z),
		}
		points := r.grenadeTrajectories[projectile.UniqueID()]
		if len(points) > 0 && sameTrajectoryPoint(points[len(points)-1], point) {
			continue
		}
		r.grenadeTrajectories[projectile.UniqueID()] = append(points, point)
	}
}

func normalizeTrajectory(points []TrajectoryPoint) []TrajectoryPoint {
	sort.SliceStable(points, func(i, j int) bool {
		return points[i].Tick < points[j].Tick
	})
	result := points[:0]
	for _, point := range points {
		if len(result) > 0 && sameTrajectoryPoint(result[len(result)-1], point) {
			continue
		}
		result = append(result, point)
	}
	return result
}

func sameTrajectoryPoint(a, b TrajectoryPoint) bool {
	return a.Tick == b.Tick && a.X == b.X && a.Y == b.Y && a.Z == b.Z
}

const droppedEquipmentMoveThresholdSquared = 16

func droppedEquipmentCategory(equipment *common.Equipment) (string, bool) {
	if equipment == nil || equipment.Type == common.EqUnknown || equipment.Type == common.EqWorld {
		return "", false
	}
	if equipment.Class() == common.EqClassGrenade {
		return "utility", true
	}
	if equipment.Type == common.EqBomb {
		return "c4", true
	}
	if equipment.Class() == common.EqClassPistols ||
		equipment.Class() == common.EqClassSMG ||
		equipment.Class() == common.EqClassHeavy ||
		equipment.Class() == common.EqClassRifle ||
		equipment.Type == common.EqKnife ||
		equipment.Type == common.EqZeus {
		return "weapon", true
	}
	return "", false
}

func carriedItem(e *common.Equipment) bool {
	return e != nil && (e.Type == common.EqZeus || isShootingWeapon(e) || isInventoryUtility(e))
}

// Two flashbangs can occupy a single weapon entity. Only expand an observed
// flash when the pawn's ammo count confirms the second one.
func completeFlashes(items []string, count uint64) []string {
	if count != 2 {
		return items
	}
	n := 0
	for _, name := range items {
		if name == common.EqFlash.String() {
			n++
		}
	}
	if n == 1 {
		return append(items, common.EqFlash.String())
	}
	return items
}

func isInventoryUtility(equipment *common.Equipment) bool {
	if equipment == nil {
		return false
	}
	switch equipment.Type {
	case common.EqFlash, common.EqSmoke, common.EqHE, common.EqMolotov, common.EqIncendiary, common.EqDecoy:
		return true
	default:
		return false
	}
}

func droppedEquipmentPositionChanged(item DroppedEquipment, x, y, z float32) bool {
	dx := item.X - x
	dy := item.Y - y
	dz := item.Z - z
	return dx*dx+dy*dy+dz*dz > droppedEquipmentMoveThresholdSquared
}

func (r *frameRecorder) closeDroppedEquipment(endTick int) {
	for entityID, active := range r.activeDroppedEquipment {
		segment := &r.droppedEquipment[active.segmentIndex]
		segment.EndTick = max(segment.StartTick, endTick)
		delete(r.activeDroppedEquipment, entityID)
	}
}

func (r *frameRecorder) extendDroppedDefuseKits(tick int) {
	for _, segmentIndex := range r.activeDroppedDefuseKits {
		if segmentIndex < 0 || segmentIndex >= len(r.droppedEquipment) {
			continue
		}
		segment := &r.droppedEquipment[segmentIndex]
		segment.EndTick = max(segment.StartTick, tick)
	}
}

func (r *frameRecorder) closeDroppedDefuseKits(endTick int) {
	for _, segmentIndex := range r.activeDroppedDefuseKits {
		if segmentIndex < 0 || segmentIndex >= len(r.droppedEquipment) {
			continue
		}
		segment := &r.droppedEquipment[segmentIndex]
		segment.EndTick = max(segment.StartTick, endTick)
	}
	r.activeDroppedDefuseKits = nil
}

func (r *frameRecorder) recordDroppedDefuseKit(tick int, frame PlayerFrame) {
	if r.currentRound == nil {
		return
	}
	if frame.SteamID != 0 {
		if lastTick, ok := r.lastDefuseKitDropTick[frame.SteamID]; ok && tick >= lastTick && tick-lastTick <= 2 {
			return
		}
		if r.lastDefuseKitDropTick == nil {
			r.lastDefuseKitDropTick = make(map[uint64]int)
		}
		r.lastDefuseKitDropTick[frame.SteamID] = tick
	}
	r.droppedEquipment = append(r.droppedEquipment, DroppedEquipment{
		StartTick:     tick,
		EndTick:       tick,
		EquipmentName: "Defuse Kit",
		Category:      "defuse_kit",
		X:             frame.X,
		Y:             frame.Y,
		Z:             frame.Z,
	})
	r.activeDroppedDefuseKits = append(r.activeDroppedDefuseKits, len(r.droppedEquipment)-1)
}

func defuseKitWasDropped(previous, current PlayerFrame) bool {
	return previous.HasDefuseKit && !current.HasDefuseKit && !current.IsAlive
}

func defuseKitWasPickedUp(previous, current PlayerFrame) bool {
	return !previous.HasDefuseKit && current.HasDefuseKit && current.IsAlive
}

func (r *frameRecorder) pickUpDroppedDefuseKit(tick int, frame PlayerFrame) {
	bestActiveIndex := -1
	bestDistance := float32(0)
	for activeIndex, segmentIndex := range r.activeDroppedDefuseKits {
		if segmentIndex < 0 || segmentIndex >= len(r.droppedEquipment) {
			continue
		}
		segment := r.droppedEquipment[segmentIndex]
		dx := segment.X - frame.X
		dy := segment.Y - frame.Y
		dz := segment.Z - frame.Z
		distance := dx*dx + dy*dy + dz*dz
		if bestActiveIndex < 0 || distance < bestDistance {
			bestActiveIndex = activeIndex
			bestDistance = distance
		}
	}
	if bestActiveIndex < 0 {
		return
	}
	segmentIndex := r.activeDroppedDefuseKits[bestActiveIndex]
	segment := &r.droppedEquipment[segmentIndex]
	segment.EndTick = max(segment.StartTick, tick-1)
	r.activeDroppedDefuseKits = append(
		r.activeDroppedDefuseKits[:bestActiveIndex],
		r.activeDroppedDefuseKits[bestActiveIndex+1:]...,
	)
}

// Only the existence of an owner matters. Key on the full handle (including
// serial) and delegate misses, including overflow, to the original resolver.
// Round boundaries and reference imports still use the uncached resolver.
type frameOwners struct {
	handles [16]uint64
	dropped [16]bool
	used    int
}

func isEquipmentDropped(equipment *common.Equipment, p demoinfocs.Parser, owners *frameOwners) bool {
	if equipment == nil || equipment.Entity == nil {
		return false
	}
	ownerValue, ok := equipment.Entity.PropertyValue("m_hOwnerEntity")
	if !ok || ownerValue.Any == nil {
		return equipment.Owner == nil
	}
	handle := ownerValue.Handle()
	if owners != nil {
		for i, key := range owners.handles[:owners.used] {
			if key == handle {
				return owners.dropped[i]
			}
		}
	}
	dropped := p.GameState().Participants().FindByPawnHandle(handle) == nil
	if owners != nil && owners.used < len(owners.handles) {
		owners.handles[owners.used] = handle
		owners.dropped[owners.used] = dropped
		owners.used++
	}
	return dropped
}

func (r *frameRecorder) rememberCurrentlyDroppedEquipment(p demoinfocs.Parser) {
	if r.priorRoundDroppedEntities == nil {
		r.priorRoundDroppedEntities = make(map[int]struct{})
	}
	for entityID, equipment := range p.GameState().Weapons() {
		_, supported := droppedEquipmentCategory(equipment)
		if supported && isEquipmentDropped(equipment, p, nil) {
			r.priorRoundDroppedEntities[entityID] = struct{}{}
		}
	}
}

func (r *frameRecorder) recordDroppedEquipment(p demoinfocs.Parser, tick int) {
	if r.currentRound == nil {
		r.closeDroppedEquipment(max(0, tick-1))
		r.discardExpiredPendingEquipmentDrops(tick)
		return
	}

	seen := make(map[int]struct{})
	// FrameDone runs synchronously on the game-state dispatch queue. The
	// roster is stable for this walk only, even if another call has the same tick.
	var owners *frameOwners
	if r.mode == desktopParse || r.mode == browserReview {
		owners = &frameOwners{}
	}
	remainingPriorRoundEntities := make(map[int]struct{})
	for entityID, equipment := range p.GameState().Weapons() {
		category, supported := droppedEquipmentCategory(equipment)
		if _, carriedOver := r.priorRoundDroppedEntities[entityID]; carriedOver {
			if supported && !(category == "c4" && r.isBombUnavailableAt(tick)) && isEquipmentDropped(equipment, p, owners) {
				remainingPriorRoundEntities[entityID] = struct{}{}
			}
			continue
		}
		if !supported || (category == "c4" && r.isBombUnavailableAt(tick)) || !isEquipmentDropped(equipment, p, owners) {
			continue
		}

		position := equipment.Entity.Position()
		x, y, z := float32(position.X), float32(position.Y), float32(position.Z)
		seen[entityID] = struct{}{}
		active, exists := r.activeDroppedEquipment[entityID]
		continuedMovement := false
		if exists && active.equipmentType != equipment.Type {
			segment := &r.droppedEquipment[active.segmentIndex]
			segment.EndTick = max(segment.StartTick, tick-1)
			delete(r.activeDroppedEquipment, entityID)
			exists = false
		}

		if exists {
			segment := &r.droppedEquipment[active.segmentIndex]
			if droppedEquipmentPositionChanged(*segment, x, y, z) {
				segment.EndTick = max(segment.StartTick, tick-1)
				exists = false
				continuedMovement = true
			} else {
				segment.EndTick = tick
				active.lastSeenTick = tick
			}
		}

		if !exists {
			if !continuedMovement {
				dropSteamID := uint64(0)
				if drop, ok := r.consumePendingEquipmentDrop(category, tick, x, y, z); ok {
					dropSteamID = drop.steamID
				} else if tick > r.currentRound.StartTick {
					dropSteamID = r.nearestPlayerToDroppedEquipment(p, float64(x), float64(y), float64(z))
				}
				noiseType := category + "_drop"
				if category == "defuse_kit" {
					noiseType = ""
				}
				active = activeDroppedEquipment{
					dropSteamID:      dropSteamID,
					noiseType:        noiseType,
					lastMovementTick: tick,
					lastX:            x,
					lastY:            y,
					lastZ:            z,
				}
			}
			r.droppedEquipment = append(r.droppedEquipment, DroppedEquipment{
				StartTick:     tick,
				EndTick:       tick,
				EquipmentName: equipment.String(),
				Category:      category,
				X:             x,
				Y:             y,
				Z:             z,
			})
			active.segmentIndex = len(r.droppedEquipment) - 1
			active.equipmentType = equipment.Type
			active.lastSeenTick = tick
		}

		if droppedEquipmentNoiseHasSettled(&active, tick, x, y, z) {
			r.recordNoise(tick, secondsToTicks(0.4, p), active.dropSteamID, float64(x), float64(y), float64(z), 700, active.noiseType)
			active.noiseEmitted = true
		}
		r.activeDroppedEquipment[entityID] = active
	}

	for entityID, active := range r.activeDroppedEquipment {
		if _, ok := seen[entityID]; ok && active.lastSeenTick == tick {
			continue
		}
		segment := &r.droppedEquipment[active.segmentIndex]
		segment.EndTick = max(segment.StartTick, tick-1)
		delete(r.activeDroppedEquipment, entityID)
	}
	r.priorRoundDroppedEntities = remainingPriorRoundEntities
	r.discardExpiredPendingEquipmentDrops(tick)

}

const pendingEquipmentDropLifetimeTicks = 8
const pendingEquipmentDropMaxDistanceSquared = 512 * 512
const droppedEquipmentNoiseSettleTicks = 6
const droppedEquipmentNoiseMovementThresholdSquared = 0.25

func droppedEquipmentNoiseHasSettled(active *activeDroppedEquipment, tick int, x, y, z float32) bool {
	dx := active.lastX - x
	dy := active.lastY - y
	dz := active.lastZ - z
	if dx*dx+dy*dy+dz*dz > droppedEquipmentNoiseMovementThresholdSquared {
		active.lastMovementTick = tick
	}
	active.lastX = x
	active.lastY = y
	active.lastZ = z

	return !active.noiseEmitted &&
		active.dropSteamID != 0 &&
		active.noiseType != "" &&
		tick-active.lastMovementTick >= droppedEquipmentNoiseSettleTicks
}

func (r *frameRecorder) nearestPlayerToDroppedEquipment(p demoinfocs.Parser, x, y, z float64) uint64 {
	nearestSteamID := uint64(0)
	nearestDistance := float64(pendingEquipmentDropMaxDistanceSquared)
	for _, player := range p.GameState().Participants().All() {
		if player == nil || r.playerID(player) == 0 || (player.Team != common.TeamTerrorists && player.Team != common.TeamCounterTerrorists) {
			continue
		}
		position := player.Position()
		dx := position.X - x
		dy := position.Y - y
		dz := position.Z - z
		distance := dx*dx + dy*dy + dz*dz
		if distance <= nearestDistance {
			nearestDistance = distance
			nearestSteamID = r.playerID(player)
		}
	}
	return nearestSteamID
}

func (r *frameRecorder) consumePendingEquipmentDrop(category string, tick int, x, y, z float32) (pendingEquipmentDrop, bool) {
	bestIndex := -1
	bestDistance := float64(0)
	for i, drop := range r.pendingEquipmentDrops {
		age := tick - drop.tick
		if age < 0 || age > pendingEquipmentDropLifetimeTicks || (drop.category != "" && drop.category != category) {
			continue
		}
		dx := drop.x - float64(x)
		dy := drop.y - float64(y)
		dz := drop.z - float64(z)
		distance := dx*dx + dy*dy + dz*dz
		if distance > pendingEquipmentDropMaxDistanceSquared {
			continue
		}
		if bestIndex < 0 || distance < bestDistance {
			bestIndex = i
			bestDistance = distance
		}
	}
	if bestIndex < 0 {
		return pendingEquipmentDrop{}, false
	}

	drop := r.pendingEquipmentDrops[bestIndex]
	r.pendingEquipmentDrops = append(r.pendingEquipmentDrops[:bestIndex], r.pendingEquipmentDrops[bestIndex+1:]...)
	return drop, true
}

func (r *frameRecorder) discardExpiredPendingEquipmentDrops(tick int) {
	kept := r.pendingEquipmentDrops[:0]
	for _, drop := range r.pendingEquipmentDrops {
		if tick-drop.tick <= pendingEquipmentDropLifetimeTicks {
			kept = append(kept, drop)
		}
	}
	r.pendingEquipmentDrops = kept
}

func (r *frameRecorder) isBombUnavailableAt(tick int) bool {
	roundStartTick := 0
	if r.currentRound != nil {
		roundStartTick = r.currentRound.StartTick
	}
	for i := len(r.bombs) - 1; i >= 0; i-- {
		event := r.bombs[i]
		if event.Tick > tick {
			continue
		}
		if event.Tick < roundStartTick {
			break
		}
		switch event.EventType {
		case "planted", "exploded", "defused":
			return true
		}
	}
	return false
}

func (r *frameRecorder) ensureStats(steamID uint64) *playerStatTracker {
	if _, ok := r.playerStats[steamID]; !ok {
		r.playerStats[steamID] = &playerStatTracker{}
	}
	return r.playerStats[steamID]
}

func tickRateOrDefault(p demoinfocs.Parser) float64 {
	tickRate := p.TickRate()
	if tickRate <= 0 {
		return 64
	}
	return tickRate
}

func ticksForSeconds(seconds, tickRate float64) int {
	if seconds <= 0 {
		return 0
	}
	if tickRate <= 0 {
		tickRate = 64
	}
	return int(seconds*tickRate + 0.5)
}

func secondsToTicks(seconds float64, p demoinfocs.Parser) int {
	return ticksForSeconds(seconds, tickRateOrDefault(p))
}

func playerFrameSampleIntervalForRate(tickRate float64) int {
	if tickRate <= 0 {
		tickRate = 64
	}
	interval := int(tickRate/float64(playerFrameSampleRate) + 0.5)
	if interval < 1 {
		return 1
	}
	return interval
}

func durationToTicks(duration time.Duration, p demoinfocs.Parser) int {
	if duration <= 0 {
		return 0
	}
	return secondsToTicks(duration.Seconds(), p)
}

func getNadeFadeTick(nadeType string, detTick int, tickRate float64) int {
	switch nadeType {
	case "smoke":
		return detTick + ticksForSeconds(18, tickRate)
	case "hegrenade":
		return detTick + 5
	case "flashbang":
		return detTick + 3
	case "molotov", "incendiary":
		return detTick + ticksForSeconds(7, tickRate)
	case "decoy":
		return detTick + ticksForSeconds(15, tickRate)
	default:
		return detTick
	}
}

func getDestroyedProjectileFadeTick(nadeType string, destroyTick int, tickRate float64) int {
	if nadeType == "molotov" || nadeType == "incendiary" {
		return destroyTick
	}
	return getNadeFadeTick(nadeType, destroyTick, tickRate)
}

func inferStationaryEndpointStartTick(trajectory []TrajectoryPoint, fallbackTick int) int {
	if len(trajectory) < 2 {
		return fallbackTick
	}

	finalPoint := trajectory[len(trajectory)-1]
	stationaryStartTick := finalPoint.Tick

	for i := len(trajectory) - 2; i >= 0; i-- {
		point := trajectory[i]
		if trajectoryDistanceSquared(point, finalPoint) > 16 {
			if stationaryStartTick > 0 {
				return stationaryStartTick
			}
			return fallbackTick
		}
		if point.Tick > 0 {
			stationaryStartTick = point.Tick
		}
	}

	return fallbackTick
}

func trajectoryDistanceSquared(a, b TrajectoryPoint) float32 {
	dx := a.X - b.X
	dy := a.Y - b.Y
	dz := a.Z - b.Z
	return dx*dx + dy*dy + dz*dz
}

func isShootingWeapon(weapon *common.Equipment) bool {
	if weapon == nil {
		return false
	}
	switch weapon.Class() {
	case common.EqClassPistols, common.EqClassSMG, common.EqClassHeavy, common.EqClassRifle:
		return true
	default:
		return false
	}
}

func isFallDamage(e events.PlayerHurt) bool {
	if e.Weapon != nil && e.Weapon.Type == common.EqWorld {
		return true
	}
	return e.WeaponString == "world" || e.WeaponString == "fall" || e.WeaponString == "falldamage"
}

func (r *frameRecorder) isRecordingInitialRound() bool {
	return r.currentRound != nil && r.currentRound.RoundNumber == 1
}

func (r *frameRecorder) markInitialRoundNonKnife() {
	if !r.isRecordingInitialRound() {
		return
	}
	r.firstRoundNonKnifeSeen = true
	r.currentRound.KnifeOnly = false
}

func (r *frameRecorder) observeInitialRoundInventory(p demoinfocs.Parser) {
	if !r.isRecordingInitialRound() || r.firstRoundNonKnifeSeen {
		return
	}

	knifeOnly, hasNonKnife := r.inspectKnifeOnlyRoundInventory(p)
	if hasNonKnife {
		r.markInitialRoundNonKnife()
		return
	}
	if knifeOnly {
		r.firstRoundKnifeOnlySeen = true
		r.currentRound.KnifeOnly = true
	}
}

func isKnifeRoundIgnoredEquipment(weapon *common.Equipment) bool {
	if weapon == nil {
		return true
	}
	switch weapon.Type {
	case common.EqBomb, common.EqKevlar, common.EqHelmet, common.EqDefuseKit:
		return true
	default:
		return false
	}
}

func (r *frameRecorder) inspectKnifeOnlyRoundInventory(p demoinfocs.Parser) (knifeOnly bool, hasNonKnife bool) {
	playersChecked := 0
	for _, player := range p.GameState().Participants().All() {
		if player == nil || r.playerID(player) == 0 || !player.IsAlive() {
			continue
		}
		if player.Team != common.TeamTerrorists && player.Team != common.TeamCounterTerrorists {
			continue
		}

		weapons := player.Weapons()
		if len(weapons) == 0 {
			continue
		}

		hasKnife := false
		for _, weapon := range weapons {
			if isKnifeRoundIgnoredEquipment(weapon) {
				continue
			}
			if weapon.Type != common.EqKnife {
				return false, true
			}
			hasKnife = true
		}
		if hasKnife {
			playersChecked++
		}
	}

	return playersChecked >= 2, false
}

func (r *frameRecorder) isKnifeOnlyRound(p demoinfocs.Parser) bool {
	knifeOnly, hasNonKnife := r.inspectKnifeOnlyRoundInventory(p)
	return knifeOnly && !hasNonKnife
}

func removeInitialKnifeRound(rounds []RoundData) []RoundData {
	if len(rounds) == 0 || !rounds[0].KnifeOnly {
		return rounds
	}

	filtered := make([]RoundData, 0, len(rounds)-1)
	for i := 1; i < len(rounds); i++ {
		round := rounds[i]
		round.RoundNumber = len(filtered) + 1
		filtered = append(filtered, round)
	}
	return filtered
}

func clampRoundEndTicks(rounds []RoundData) []RoundData {
	for i := 0; i < len(rounds)-1; i++ {
		maxEndTick := rounds[i+1].StartTick - 1
		if maxEndTick > rounds[i].StartTick && rounds[i].EndTick > maxEndTick {
			rounds[i].EndTick = maxEndTick
		}
	}
	return rounds
}

func bombsiteString(site events.Bombsite) string {
	switch site {
	case events.BombsiteA:
		return "A"
	case events.BombsiteB:
		return "B"
	default:
		return ""
	}
}

func (info *PlayerInfo) applyStats(stats *playerStatTracker) {
	if stats == nil {
		return
	}
	info.StatsAvailable = true
	info.DamageAudit = &stats.audit
	info.Assists = stats.assists
	info.Kills = stats.kills
	info.Deaths = stats.deaths
	info.TotalDamage = stats.totalDamage
	info.UtilityDamage = stats.utilityDamage
	info.UtilityDamageTaken = stats.utilityDamageTaken
	info.UtilityThrows = stats.utilityThrows
	info.UtilityRoundsWithThrows = stats.utilityRoundsWithThrows
	info.EnemiesFlashed = stats.enemiesFlashed
	info.FlashAssists = stats.flashAssists
}

// A bot seen only during freeze time has no scoreboard entry. Its frames
// would otherwise create a phantom participant during 2D normalization.
func (r *frameRecorder) dropFreezeOnlyBotFrames() {
	if len(r.bots) == 0 {
		return
	}
	kept := r.playerFrames[:0]
	for i := range r.playerFrames {
		id := r.playerFrames[i].SteamID
		if id < 1<<62 || r.playerTotalRounds[id] > 0 {
			kept = append(kept, r.playerFrames[i])
		}
	}
	r.playerFrames = kept
}

func (r *frameRecorder) buildReplayData(p demoinfocs.Parser) *ReplayData {
	r.closeDroppedEquipment(r.maxTick)
	replay := &ReplayData{}
	tickRate := int(tickRateOrDefault(p))
	bombTimeSeconds := float32(40)
	if bombTime, err := p.GameState().Rules().BombTime(); err == nil && bombTime > 0 {
		bombTimeSeconds = float32(bombTime.Seconds())
	}

	replay.Header = DemoHeader{
		MapName:         r.mapName,
		TickRate:        tickRate,
		TotalTicks:      r.maxTick,
		ServerName:      r.serverName,
		BombTimeSeconds: bombTimeSeconds,
	}

	replay.Kills = r.kills
	replay.VoicePackets = r.voicePackets
	replay.DamageMeasured = len(r.damageEvents) > 0
	replay.DamageEvents = r.damageEvents
	replay.ShotEvents = r.shotEvents
	replay.Throws = r.throws
	replay.Nades = r.nades
	replay.Flashes = r.flashes
	replay.Noises = r.noises
	replay.Bombs = r.bombs
	replay.DroppedEquipment = r.droppedEquipment
	// Keep playback padding separate from combat credits.
	replay.Rounds = clampRoundEndTicks(r.rounds)
	r.dropFreezeOnlyBotFrames()
	replay.PlayerFrames = r.playerFrames
	seenPlayers := make(map[uint64]bool)

	replay.Map = MapData{
		Name:   r.mapName,
		Scale:  4.4,
		Width:  1024,
		Height: 1024,
	}

	for _, player := range p.GameState().Participants().All() {
		if player == nil || r.playerID(player) == 0 {
			continue
		}
		if seenPlayers[r.playerID(player)] || r.playerTotalRounds[r.playerID(player)] == 0 {
			continue
		}
		seenPlayers[r.playerID(player)] = true
		info := PlayerInfo{
			SteamID: r.playerID(player),
			Name:    player.Name,
			Team:    int(player.Team),
			Score:   player.Score(),
		}
		info.applyStats(r.playerStats[r.playerID(player)])
		replay.Players = append(replay.Players, info)
	}

	for id, info := range r.participants {
		if !seenPlayers[id] && r.playerTotalRounds[id] > 0 {
			info.applyStats(r.playerStats[id])
			replay.Players = append(replay.Players, info)
		}
	}
	sort.Slice(replay.Players, func(i, j int) bool { return replay.Players[i].SteamID < replay.Players[j].SteamID })
	// Only connections assigned an ID by the IsBot branch of playerID.
	for _, id := range r.bots {
		i := sort.Search(len(replay.Players), func(i int) bool { return replay.Players[i].SteamID >= id })
		if i < len(replay.Players) && replay.Players[i].SteamID == id {
			replay.Players[i].RecordedBot = true
		}
	}
	for i := range replay.Players {
		steamID := replay.Players[i].SteamID
		totalRounds := r.playerTotalRounds[steamID]
		contributions := r.playerRoundContributions[steamID]
		replay.Players[i].RoundsPlayed = totalRounds
		replay.Players[i].Board = r.board[steamID]
		replay.Players[i].KASTRounds = contributions
		// ADR is damage per round actually played by this player, not per map round.
		// This matters for substitutions, reconnects and partial participation.
		if totalRounds > 0 {
			if replay.Players[i].TotalDamage > 0 {
				replay.Players[i].ADR = float64(replay.Players[i].TotalDamage) / float64(totalRounds)
			}
			replay.Players[i].KAST = 100 * contributions / totalRounds
		}
	}

	return replay
}

func projectileClassType(name string) string {
	switch name {
	case "CHEGrenadeProjectile":
		return "hegrenade"
	case "CSmokeGrenadeProjectile":
		return "smoke"
	case "CFlashbangProjectile":
		return "flashbang"
	case "CDecoyProjectile":
		return "decoy"
	default:
		// Molotov and incendiary can share a class. Do not guess.
		return "unknown"
	}
}

func nadeTypeString(et common.EquipmentType) string {
	switch et {
	case common.EqSmoke:
		return "smoke"
	case common.EqHE:
		return "hegrenade"
	case common.EqFlash:
		return "flashbang"
	case common.EqMolotov:
		return "molotov"
	case common.EqIncendiary:
		return "incendiary"
	case common.EqDecoy:
		return "decoy"
	default:
		return "unknown"
	}
}

func nadeRadius(nadeType string) float32 {
	switch nadeType {
	case "smoke":
		return 200
	case "hegrenade":
		return 250
	case "flashbang":
		return 400
	case "molotov", "incendiary":
		return 150
	case "decoy":
		return 200
	default:
		return 100
	}
}

func roundEndReasonString(reason events.RoundEndReason) string {
	switch reason {
	case events.RoundEndReasonCTWin:
		return "ct_win"
	case events.RoundEndReasonTerroristsWin:
		return "t_win"
	case events.RoundEndReasonTargetBombed:
		return "bomb_detonated"
	case events.RoundEndReasonBombDefused:
		return "bomb_defused"
	case events.RoundEndReasonTargetSaved:
		return "target_saved"
	case events.RoundEndReasonDraw:
		return "draw"
	case events.RoundEndReasonCTSurrender:
		return "ct_surrender"
	case events.RoundEndReasonTerroristsSurrender:
		return "t_surrender"
	default:
		return "unknown"
	}
}
