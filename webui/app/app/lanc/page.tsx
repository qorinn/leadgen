"use client";

/**
 * A napi lanc ELO folyamatabraja.
 *
 * ⚠️ A LEPESLISTA NEM ITT VAN. Az `/api/schedule/lanc` adja, ami a
 * `schedule.lepesek()`-bol epul -- igy egy jovobeli uj lanc-lepes
 * automatikusan megjelenik itt is, kod-modositas nelkul. Ez nem kenyelmi
 * kerdes: a WEBUI-TERV.md invarianca szerint uzleti listat TILOS a
 * frontendbe drotozni, es tesztsor is orzi.
 */
import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Check,
  ChevronDown,
  Circle,
  Loader2,
  MinusCircle,
  Play,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Betoltes } from "@/components/betoltes";
import { HibaAllapot } from "@/components/hiba-allapot";
import { api, ApiError, type LancAllapot, type LancLepes } from "@/lib/api";
import { formatDatum } from "@/lib/format";

// Amig fut a lanc, surun kerdezunk; ha all, ritkan. A vegpont olcso (egy
// naplo-olvasas es egy pgrep), de felesleges terhelest nem csinalunk.
const FRISSITES_FUT_MS = 3000;
const FRISSITES_ALL_MS = 30000;

type AllapotStilus = {
  cimke: string;
  ikon: typeof Check;
  szin: string;
  keret: string;
};

// Megjelenitesi dontes (szin, ikon, magyar felirat) -- ez NEM uzleti szabaly.
// Az allapot-KULCSOKAT a backend adja; ha uj kulcs jonne, a `default` ag
// kezeli, nem torik el az oldal.
function stilus(allapot: string): AllapotStilus {
  switch (allapot) {
    case "ok":
      return { cimke: "kész", ikon: Check,
               szin: "text-emerald-600 dark:text-emerald-400",
               keret: "border-emerald-500/40 bg-emerald-500/5" };
    case "hibas":
      return { cimke: "hibára futott", ikon: X,
               szin: "text-red-600 dark:text-red-400",
               keret: "border-red-500/50 bg-red-500/5" };
    case "fut":
      return { cimke: "most fut", ikon: Loader2,
               szin: "text-blue-600 dark:text-blue-400",
               keret: "border-blue-500/50 bg-blue-500/5" };
    case "megszakadt":
      return { cimke: "megszakadt", ikon: AlertTriangle,
               szin: "text-amber-600 dark:text-amber-400",
               keret: "border-amber-500/50 bg-amber-500/5" };
    case "kimaradt":
      return { cimke: "kimaradt", ikon: MinusCircle,
               szin: "text-muted-foreground", keret: "border-dashed" };
    case "var":
      return { cimke: "vár", ikon: Circle,
               szin: "text-muted-foreground", keret: "" };
    default:
      return { cimke: "nem futott", ikon: Circle,
               szin: "text-muted-foreground", keret: "" };
  }
}

function idotartam(mp: number | null | undefined): string {
  if (mp == null) return "—";
  const perc = Math.floor(mp / 60);
  const masodperc = mp % 60;
  if (perc < 60) return `${perc} perc ${masodperc} mp`;
  return `${Math.floor(perc / 60)} óra ${perc % 60} perc`;
}

function LepesSor({ lepes, utolso }: { lepes: LancLepes; utolso: boolean }) {
  const [nyitva, setNyitva] = useState(lepes.allapot === "hibas");
  const st = stilus(lepes.allapot);
  const Ikon = st.ikon;
  const vanKimenet = lepes.kimenet.length > 0;

  return (
    <div className="flex gap-3">
      {/* Idovonal: ikon + osszekoto vonal */}
      <div className="flex flex-col items-center">
        <div
          className={`flex size-7 shrink-0 items-center justify-center rounded-full border ${st.keret || "border-border"}`}
        >
          <Ikon
            className={`size-4 ${st.szin} ${lepes.allapot === "fut" ? "animate-spin" : ""}`}
            aria-hidden
          />
        </div>
        {!utolso && <div className="w-px flex-1 bg-border" />}
      </div>

      <div className={`mb-3 flex-1 rounded-md border p-3 ${st.keret}`}>
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-muted-foreground">{lepes.sorszam}.</span>
          <span className="font-medium">{lepes.nev}</span>
          <Badge variant={lepes.allapot === "hibas" ? "destructive" : "secondary"}>
            {st.cimke}
          </Badge>
          {lepes.kotelezo && <Badge variant="outline">kötelező</Badge>}
          {lepes.hiba && (
            <span className="text-xs font-medium text-red-600 dark:text-red-400">
              {lepes.hiba}
            </span>
          )}
        </div>

        <p className="mt-1 text-sm text-muted-foreground">{lepes.magyarazat}</p>

        {lepes.parancs && (
          <code className="mt-1 block text-xs text-muted-foreground">
            {lepes.parancs}
          </code>
        )}

        {vanKimenet && (
          <>
            <Button
              variant="ghost"
              size="sm"
              className="mt-2 h-7 px-2 text-xs"
              onClick={() => setNyitva((v) => !v)}
            >
              <ChevronDown
                className={`size-3 transition-transform ${nyitva ? "rotate-180" : ""}`}
                aria-hidden
              />
              {nyitva ? "Napló elrejtése" : `Napló (${lepes.kimenet.length} sor)`}
            </Button>
            {nyitva && (
              <pre className="mt-2 max-h-64 overflow-auto rounded bg-muted p-2 text-xs whitespace-pre-wrap">
                {lepes.kimenet.join("\n")}
              </pre>
            )}
          </>
        )}
      </div>
    </div>
  );
}

function Osszegzes({ adat }: { adat: LancAllapot }) {
  const kesz = adat.lepesek.filter((l) => l.allapot === "ok").length;
  const hibas = adat.lepesek.filter((l) => l.allapot === "hibas");
  const szazalek = adat.lepesek.length
    ? Math.round(((kesz + hibas.length) / adat.lepesek.length) * 100)
    : 0;

  return (
    <div className="flex flex-col gap-3 rounded-md border p-4">
      <div className="flex flex-wrap items-center gap-2">
        {adat.fut ? (
          <Badge className="gap-1">
            <Loader2 className="size-3 animate-spin" aria-hidden />
            fut
          </Badge>
        ) : adat.befejezodott ? (
          <Badge variant="secondary">befejeződött</Badge>
        ) : adat.kezdet ? (
          <Badge variant="destructive">megszakadt</Badge>
        ) : (
          <Badge variant="outline">még nem futott</Badge>
        )}
        {adat.megallt && (
          <Badge variant="destructive">kötelező lépés bukott — a lánc megállt</Badge>
        )}
        {hibas.length > 0 && (
          <Badge variant="destructive">
            {hibas.length} hibás lépés
          </Badge>
        )}
      </div>

      <div className="h-2 overflow-hidden rounded-full bg-muted">
        <div
          className={`h-full transition-all ${hibas.length ? "bg-amber-500" : "bg-emerald-500"}`}
          style={{ width: `${szazalek}%` }}
        />
      </div>

      <div className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
        <div>
          <div className="text-xs text-muted-foreground">Indult</div>
          <div>{formatDatum(adat.kezdet) ?? "—"}</div>
        </div>
        <div>
          <div className="text-xs text-muted-foreground">
            {adat.fut ? "Eddig tartott" : "Időtartam"}
          </div>
          <div>{idotartam(adat.eltelt_mp)}</div>
        </div>
        <div>
          <div className="text-xs text-muted-foreground">Lépések</div>
          <div>
            {kesz} / {adat.lepesek.length} kész
          </div>
        </div>
        <div>
          <div className="text-xs text-muted-foreground">Napló frissült</div>
          <div>{formatDatum(adat.utoljara_irva) ?? "—"}</div>
        </div>
      </div>

      {hibas.length > 0 && (
        <div className="rounded-md border border-red-500/40 bg-red-500/5 p-3 text-sm">
          <div className="mb-1 flex items-center gap-2 font-medium">
            <AlertTriangle className="size-4 text-red-600 dark:text-red-400" aria-hidden />
            Hibára futott lépések
          </div>
          <ul className="list-inside list-disc text-muted-foreground">
            {hibas.map((l) => (
              <li key={l.nev}>
                <span className="font-medium text-foreground">{l.nev}</span> ({l.hiba})
                {l.kotelezo && " — kötelező lépés"}
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs text-muted-foreground">
            Újraindítás: a &bdquo;Futtatás&rdquo; oldalon, vagy a lépésnél írt paranccsal.
          </p>
        </div>
      )}
    </div>
  );
}

export default function LancPage() {
  const [adat, setAdat] = useState<LancAllapot | null>(null);
  const [hiba, setHiba] = useState<string | null>(null);

  const betolt = useCallback(() => {
    api
      .lancAllapot()
      .then((d) => {
        setAdat(d);
        setHiba(null);
      })
      .catch((err: unknown) => {
        setHiba(err instanceof ApiError ? err.message : "Ismeretlen hiba");
      });
  }, []);

  useEffect(betolt, [betolt]);

  // Amig fut a lanc, surun frissitunk. A `adat?.fut` fuggoseg miatt a
  // periodus MAGATOL atall, amint a lanc elindul vagy befejezodik.
  useEffect(() => {
    const ms = adat?.fut ? FRISSITES_FUT_MS : FRISSITES_ALL_MS;
    const id = setInterval(betolt, ms);
    return () => clearInterval(id);
  }, [betolt, adat?.fut]);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-semibold">Napi lánc</h1>
        <Button variant="outline" size="sm" onClick={betolt}>
          <Play className="size-4" aria-hidden />
          Frissítés
        </Button>
      </div>

      <p className="text-sm text-muted-foreground">
        A legutóbbi (vagy éppen futó) lánc állapota lépésenként. Amíg fut,
        magától frissül.
      </p>

      {hiba ? (
        <HibaAllapot uzenet={hiba} ujra={betolt} />
      ) : !adat ? (
        <Betoltes sorok={6} />
      ) : (
        <>
          <Osszegzes adat={adat} />
          <div className="flex flex-col">
            {adat.lepesek.map((l, i) => (
              <LepesSor
                key={l.nev + String(l.sorszam)}
                lepes={l}
                utolso={i === adat.lepesek.length - 1}
              />
            ))}
          </div>
          <p className="text-xs text-muted-foreground">
            Napló: <code>{adat.naplo_utvonal}</code>
          </p>
        </>
      )}
    </div>
  );
}
