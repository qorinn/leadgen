"use client";

import { CheckCircle2 } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, ApiError } from "@/lib/api";

interface ContactFormProps {
  companyId: string;
  /** Iras utan ujratoltes -- nincs optimista frissites (WEBUI-TERV.md F5). */
  onKesz: () => void;
}

/** Kezzel ellenorzott email cim felvetele.
 *
 * A parancssori parja a leadgen/review.py add_contact fuggvenye (UGYANAZ a
 * fuggveny, egy forras a ket hivonak).
 *
 * MIERT KELL: a scraper nem mindig talalja meg a kozponti cimet (eldobja egy
 * szuro, vagy a kapcsolat oldal kepen tartja), a felhasznalo viszont egy perc
 * alatt megnezi. Eddig csak a parancssorbol lehetett bevinni.
 *
 * A HAROM MELLEKHATAST (kontakt felvetele, `preferred_contact_id`, a mar
 * sorban allo level atallitasa) a leadgen/review.py vegzi -- ez a komponens
 * csak beviszi a cimet, es elmondja, mi tortent. */
export function ContactForm({ companyId, onKesz }: ContactFormProps) {
  const [email, setEmail] = useState("");
  const [uzenet, setUzenet] = useState<string | null>(null);
  const [hiba, setHiba] = useState<string | null>(null);
  const [mentes, setMentes] = useState(false);

  async function felvesz() {
    setHiba(null);
    setUzenet(null);
    setMentes(true);
    try {
      const e = await api.reviewAddContact(companyId, email);
      // A tipusnevet (`generic` / `personal`) a szerver adja -- a frontend
      // nem forditja le es nem ertelmezi (WEBUI Invariansok #1).
      const reszek = [
        e.mar_letezett
          ? "Ez a cím már ismert volt, most ez lett a kiküldési cím."
          : `Felvéve (${e.email_type}), és ez lett a kiküldési cím.`,
      ];
      if (e.kikuldesre_all) {
        reszek.push("A már sorban álló levél is erre a címre megy.");
      }
      reszek.push("A leads.csv-be exporttal kerül be.");
      setUzenet(reszek.join(" "));
      setEmail("");
      onKesz();
    } catch (err) {
      setHiba(err instanceof ApiError ? err.message : "Ismeretlen hiba");
    } finally {
      setMentes(false);
    }
  }

  return (
    <div className="flex flex-col gap-3 rounded-md border p-3">
      <div>
        <p className="text-sm font-medium">Email cím hozzáadása</p>
        <p className="text-xs text-muted-foreground">
          Amit itt megadsz, azt embernek tekintjük, aki ellenőrizte: a helyi
          szűrő nem dobja el. A validáció az export kapujában ettől függetlenül
          lefut. Ez lesz a cég kiküldési címe a többi helyett.
        </p>
      </div>

      <div className="flex flex-wrap items-end gap-2">
        <div className="flex flex-col gap-1">
          <Label htmlFor="uj-email">Email cím</Label>
          <Input
            id="uj-email"
            type="email"
            placeholder="pl. info@cegnev.hu"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && email.trim() && !mentes) felvesz();
            }}
            className="w-72"
          />
        </div>
        <Button size="sm" disabled={mentes || !email.trim()} onClick={felvesz}>
          {mentes ? "Mentés…" : "Hozzáadás"}
        </Button>
      </div>

      {uzenet && (
        <p className="flex items-start gap-1.5 text-sm text-muted-foreground">
          <CheckCircle2 className="mt-0.5 size-4 shrink-0" />
          {uzenet}
        </p>
      )}
      {hiba && <p className="text-sm text-destructive">{hiba}</p>}
    </div>
  );
}
