// Écran Points de collecte (Membre 2). Utilise api.js du Membre 1 : apiFetch, escapeHtml, showToast, initAuthLayout.
const COULEURS = { haute: "#dc2626", moyenne: "#f59e0b", basse: "#16a34a" };
const TYPES = { conteneur: "Conteneur", marche: "Marché", hopital: "Hôpital", ecole: "École", gare: "Gare",
                quartier: "Quartier", decharge_sauvage: "Décharge sauvage" };
const NIVEAUX = { vide: "Vide", moyen: "Moyen", plein: "Plein", debordant: "Débordant" };
const ORDRE_PRIO = { haute: 0, moyenne: 1, basse: 2 };
const DEPOT_DEFAUT = { nom: "Dépôt central", lat: 30.462, lng: -8.85 };

let points = [], tri = { cle: "id", sens: 1 }, carte, marqueurs;

function ouvrirModal(id) { document.getElementById(id).classList.add("open"); }
function fermerModal(id) { document.getElementById(id).classList.remove("open"); }
const val = (id) => document.getElementById(id).value;

// ---------- Carte (F-PT-01) : setView + invalidateSize, correctif du bug de la v1 ----------
async function initCarte() {
  let depot = DEPOT_DEFAUT;
  try { depot = (await apiFetch("/api/parametres")).depot || DEPOT_DEFAUT; } catch (_) { /* repli Taroudant */ }
  carte = L.map("map").setView([depot.lat, depot.lng], 13);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap" }).addTo(carte);
  L.marker([depot.lat, depot.lng], { title: depot.nom }).addTo(carte).bindPopup("<b>" + escapeHtml(depot.nom) + "</b>");
  marqueurs = L.layerGroup().addTo(carte);
  carte.on("click", (e) => ouvrirFormulaire(null, e.latlng));
  setTimeout(() => carte.invalidateSize(), 0);
  window.addEventListener("resize", () => carte.invalidateSize());
}

function dessinerMarqueurs() {
  marqueurs.clearLayers();
  points.forEach((p) => {
    L.circleMarker([p.lat, p.lng], {
      radius: 9, color: "#fff", weight: 2, fillColor: COULEURS[p.priorite], fillOpacity: 0.95, opacity: p.actif ? 1 : 0.4,
    }).addTo(marqueurs).bindPopup(
      `<b>${escapeHtml(p.nom)}</b><br>${escapeHtml(TYPES[p.type] || p.type)} · ${escapeHtml(p.kg_estime)} kg<br>` +
      `Niveau : ${escapeHtml(NIVEAUX[p.niveau_remplissage])} · Priorité : ${escapeHtml(p.priorite)}<br>` +
      `<button class="btn btn-primary btn-sm" onclick="modifier(${p.id})">Modifier</button> ` +
      `<button class="btn btn-secondary btn-sm" onclick="fiche(${p.id})">Fiche</button>`
    );
  });
}

// ---------- Liste : recherche, filtres, tri (F-PT-02) ----------
async function charger() {
  const qs = new URLSearchParams();
  [["q", "f-q"], ["priorite", "f-priorite"], ["type", "f-type"], ["niveau", "f-niveau"]].forEach(([k, id]) => {
    if (val(id).trim()) qs.set(k, val(id).trim());
  });
  try { points = await apiFetch("/api/points?" + qs); } catch (e) { return showToast(e.message, "error"); }
  afficher();
}

function afficher() {
  const tries = [...points].sort((a, b) => {
    const [x, y] = tri.cle === "priorite" ? [ORDRE_PRIO[a.priorite], ORDRE_PRIO[b.priorite]] : [a[tri.cle], b[tri.cle]];
    return (x > y ? 1 : x < y ? -1 : 0) * tri.sens;
  });
  document.getElementById("compteur").textContent = `(${points.length})`;
  document.getElementById("tbody").innerHTML = tries.length ? tries.map((p) => `
    <tr class="${p.actif ? "" : "pc-inactif"}">
      <td><a href="#" onclick="fiche(${p.id});return false">${escapeHtml(p.nom)}</a>${p.actif ? "" : " (désactivé)"}</td>
      <td>${escapeHtml(TYPES[p.type] || p.type)}</td><td>${escapeHtml(p.kg_estime)}</td>
      <td>${escapeHtml(NIVEAUX[p.niveau_remplissage])}</td>
      <td><span class="badge badge-${escapeHtml(p.priorite)}">${escapeHtml(p.priorite)}</span>${p.priorite_mode === "automatique" ? ' <span class="pc-auto">auto</span>' : ""}</td>
      <td class="pc-actions">
        <button class="btn btn-secondary btn-sm" onclick="modifier(${p.id})">Modifier</button>
        <button class="btn btn-danger btn-sm" onclick="supprimer(${p.id})">Supprimer</button>
      </td>
    </tr>`).join("")
    : `<tr><td colspan="6" class="pc-vide">Aucun point. Cliquez sur la carte ou importez un fichier CSV.</td></tr>`;
  dessinerMarqueurs();
}

// ---------- Modale ajout / modification (F-PT-01, F-PT-03, F-PT-08) ----------
function ouvrirFormulaire(p, latlng) {
  const lat = p ? p.lat : latlng.lat, lng = p ? p.lng : latlng.lng;
  document.getElementById("modal-titre").textContent = p ? "Modifier le point" : "Nouveau point de collecte";
  document.getElementById("p-id").value = p ? p.id : "";
  document.getElementById("p-lat").value = lat;
  document.getElementById("p-lng").value = lng;
  document.getElementById("p-pos").value = `${(+lat).toFixed(5)}, ${(+lng).toFixed(5)}`;
  document.getElementById("p-nom").value = p ? p.nom : "";
  document.getElementById("p-type").value = p ? p.type : "conteneur";
  document.getElementById("p-kg").value = p ? p.kg_estime : "";
  document.getElementById("p-niveau").value = p ? p.niveau_remplissage : "moyen";
  document.getElementById("p-prio").value = p && p.priorite_mode === "manuelle" ? p.priorite : "automatique";
  document.getElementById("p-erreur").textContent = "";
  ouvrirModal("modal-point");
  document.getElementById("p-nom").focus();
}

function modifier(id) { carte.closePopup(); ouvrirFormulaire(points.find((p) => p.id === id)); }

async function enregistrer(e) {
  e.preventDefault();
  const id = val("p-id");
  const corps = {
    nom: val("p-nom"), lat: val("p-lat"), lng: val("p-lng"), type: val("p-type"),
    kg_estime: val("p-kg"), niveau_remplissage: val("p-niveau"), priorite: val("p-prio"),
  };
  try {
    await apiFetch(id ? `/api/points/${id}` : "/api/points", { method: id ? "PUT" : "POST", body: JSON.stringify(corps) });
    fermerModal("modal-point");
    showToast(id ? "Point modifié" : "Point ajouté");
    charger();
  } catch (err) { document.getElementById("p-erreur").textContent = err.message; }
}

// ---------- Suppression avec confirmation (F-PT-04) ----------
async function supprimer(id) {
  const p = points.find((x) => x.id === id);
  if (!confirm(`Supprimer « ${p.nom} » ?`)) return;
  try {
    const r = await apiFetch(`/api/points/${id}`, { method: "DELETE" });
    showToast(r.message || "Point supprimé", r.desactive ? "warning" : "success");
    charger();
  } catch (e) { showToast(e.message, "error"); }
}

// ---------- Fiche détail (F-PT-07) ----------
async function fiche(id) {
  carte.closePopup();
  try {
    const p = await apiFetch(`/api/points/${id}`);
    const ligne = (l, v) => `<dt>${l}</dt><dd>${escapeHtml(v ?? "—")}</dd>`;
    document.getElementById("fiche-titre").textContent = p.nom;
    document.getElementById("fiche-corps").innerHTML = `<dl class="pc-fiche">` +
      ligne("Type", TYPES[p.type]) + ligne("Position", `${p.lat.toFixed(5)}, ${p.lng.toFixed(5)}`) +
      ligne("Quantité", p.kg_estime + " kg") + ligne("Niveau", NIVEAUX[p.niveau_remplissage]) +
      ligne("Taux de remplissage", p.taux_remplissage_pct + " %") +
      ligne("Priorité", p.priorite + (p.priorite_mode === "automatique" ? " (automatique)" : " (manuelle)")) +
      ligne("Dernière collecte", p.derniere_collecte ? new Date(p.derniere_collecte).toLocaleDateString("fr-FR") : "Jamais") +
      ligne("Statut", p.actif ? "Actif" : "Désactivé") + `</dl>
      <p class="pc-aide">L'historique des collectes et les analyses IA apparaîtront ici avec les modules Tournées et IA.</p>`;
    ouvrirModal("modal-fiche");
  } catch (e) { showToast(e.message, "error"); }
}

// ---------- Import / export CSV (F-PT-06) ----------
async function exporter() {
  // apiFetch lit du JSON : on utilise fetch directement avec le jeton pour récupérer le CSV brut.
  try {
    const r = await fetch("/api/points/export", { headers: { Authorization: "Bearer " + getToken() } });
    if (!r.ok) throw new Error("Export impossible (erreur " + r.status + ")");
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(await r.blob()), download: "points.csv" });
    a.click();
    URL.revokeObjectURL(a.href);
  } catch (e) { showToast(e.message, "error"); }
}

async function importer(e) {
  const fichier = e.target.files[0];
  if (!fichier) return;
  const fd = new FormData();
  fd.append("fichier", fichier);
  try {
    const r = await apiFetch("/api/points/import", { method: "POST", body: fd });
    showToast(`${r.importes} point(s) importé(s)` + (r.erreurs.length ? `, ${r.erreurs.length} ligne(s) refusée(s)` : ""),
              r.erreurs.length ? "warning" : "success");
    if (r.erreurs.length) alert("Lignes refusées :\n" + r.erreurs.map((x) => `Ligne ${x.ligne} : ${x.erreur}`).join("\n"));
  } catch (err) { showToast(err.message, "error"); }
  e.target.value = "";
  charger();
}

// ---------- Démarrage ----------
document.addEventListener("DOMContentLoaded", async () => {
  const user = await initAuthLayout(["admin", "operateur"]);
  if (!user) return;

  const options = Object.entries(TYPES).map(([v, l]) => `<option value="${v}">${l}</option>`).join("");
  document.getElementById("p-type").innerHTML = options;
  document.getElementById("f-type").innerHTML += options;

  await initCarte();
  charger();

  ["f-priorite", "f-type", "f-niveau"].forEach((id) => document.getElementById(id).addEventListener("change", charger));
  let t;
  document.getElementById("f-q").addEventListener("input", () => { clearTimeout(t); t = setTimeout(charger, 250); });
  document.querySelectorAll("th[data-tri]").forEach((th) => th.addEventListener("click", () => {
    tri = { cle: th.dataset.tri, sens: tri.cle === th.dataset.tri ? -tri.sens : 1 };
    afficher();
  }));
  document.getElementById("btn-ajout").onclick = () => ouvrirFormulaire(null, carte.getCenter());
  document.getElementById("btn-export").onclick = exporter;
  document.getElementById("f-import").onchange = importer;
  document.getElementById("form-point").onsubmit = enregistrer;
  document.querySelectorAll("[data-fermer]").forEach((b) => (b.onclick = () => fermerModal(b.dataset.fermer)));
});
