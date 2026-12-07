// Écran Camions (Membre 2). Utilise api.js du Membre 1 : apiFetch, escapeHtml, showToast, initAuthLayout.
let camions = [];
const LIBELLE_STATUT = { disponible: "Disponible", maintenance: "En maintenance", en_tournee: "En tournée" };
const BADGE_STATUT = { disponible: "success", maintenance: "danger", en_tournee: "warning" };
const val = (id) => document.getElementById(id).value;

function ouvrirModal(id) { document.getElementById(id).classList.add("open"); }
function fermerModal(id) { document.getElementById(id).classList.remove("open"); }

async function charger() {
  try { camions = await apiFetch("/api/trucks"); } catch (e) { return showToast(e.message, "error"); }
  document.getElementById("compteur").textContent = `(${camions.length})`;
  document.getElementById("tbody").innerHTML = camions.length ? camions.map((c) => {
    const prochaine = `${Math.round(c.km_avant_maintenance)} km` +
      (c.prochaine_maintenance_date ? ` ou le ${new Date(c.prochaine_maintenance_date).toLocaleDateString("fr-FR")}` : "");
    const enTournee = c.statut === "en_tournee" ? " disabled" : "";
    return `<tr>
      <td>${escapeHtml(c.nom)}</td><td>${escapeHtml(c.capacite_kg)} kg</td>
      <td><span class="badge badge-${BADGE_STATUT[c.statut] || "info"}">${escapeHtml(LIBELLE_STATUT[c.statut] || c.statut)}</span></td>
      <td>${escapeHtml(c.km_total)}</td><td>${escapeHtml(prochaine)}</td><td>${escapeHtml(c.chauffeur_nom || "—")}</td>
      <td class="pc-actions">
        <button class="btn btn-secondary btn-sm" onclick="modifier(${c.id})">Modifier</button>
        <button class="btn btn-secondary btn-sm" onclick="basculer(${c.id})"${enTournee}>${c.statut === "maintenance" ? "Remettre en service" : "Mettre en maintenance"}</button>
        <button class="btn btn-secondary btn-sm" onclick="historique(${c.id})">Historique</button>
        <button class="btn btn-danger btn-sm" onclick="supprimer(${c.id})"${enTournee}>Supprimer</button>
      </td></tr>`;
  }).join("") : `<tr><td colspan="7" class="pc-vide">Aucun camion. Ajoutez le premier avec le formulaire ci-dessus.</td></tr>`;
}

function reinitialiser() {
  document.getElementById("form-camion").reset();
  document.getElementById("c-id").value = "";
  document.getElementById("form-titre").textContent = "Ajouter un camion";
  document.getElementById("c-submit").textContent = "Ajouter le camion";
  document.getElementById("c-annuler").hidden = true;
  document.getElementById("c-erreur").textContent = "";
}

function modifier(id) {
  const c = camions.find((x) => x.id === id);
  document.getElementById("c-id").value = c.id;
  document.getElementById("c-nom").value = c.nom;
  document.getElementById("c-cap").value = c.capacite_kg;
  document.getElementById("c-conso").value = c.conso_l_100km;
  document.getElementById("c-seuil").value = c.seuil_maintenance_km;
  document.getElementById("c-chauffeur").value = c.chauffeur_id ?? "";
  document.getElementById("form-titre").textContent = "Modifier « " + c.nom + " »";
  document.getElementById("c-submit").textContent = "Enregistrer les modifications";
  document.getElementById("c-annuler").hidden = false;
  document.getElementById("c-nom").focus();
}

async function enregistrer(e) {
  e.preventDefault();
  const id = val("c-id");
  const corps = { nom: val("c-nom"), capacite_kg: val("c-cap"), conso_l_100km: val("c-conso"),
                  seuil_maintenance_km: val("c-seuil"), chauffeur_id: val("c-chauffeur") };
  try {
    await apiFetch(id ? `/api/trucks/${id}` : "/api/trucks", { method: id ? "PUT" : "POST", body: JSON.stringify(corps) });
    showToast(id ? "Camion modifié" : "Camion ajouté");
    reinitialiser();
    charger();
  } catch (err) { document.getElementById("c-erreur").textContent = err.message; }
}

async function basculer(id) {
  const c = camions.find((x) => x.id === id);
  const statut = c.statut === "maintenance" ? "disponible" : "maintenance";
  try {
    await apiFetch(`/api/trucks/${id}`, { method: "PUT", body: JSON.stringify({ statut }) });
    showToast("Statut mis à jour");
    charger();
  } catch (e) { showToast(e.message, "error"); }
}

async function supprimer(id) {
  const c = camions.find((x) => x.id === id);
  if (!confirm(`Supprimer le camion « ${c.nom} » ?`)) return;
  try { await apiFetch(`/api/trucks/${id}`, { method: "DELETE" }); showToast("Camion supprimé"); charger(); }
  catch (e) { showToast(e.message, "error"); }
}

async function historique(id) {
  const c = camions.find((x) => x.id === id);
  document.getElementById("histo-titre").textContent = "Historique de " + c.nom;
  try {
    const h = await apiFetch(`/api/trucks/${id}/historique`);
    document.getElementById("histo-corps").innerHTML = h.length
      ? `<table><thead><tr><th>Date</th><th>Km</th><th>Charge</th><th>Statut</th></tr></thead><tbody>` +
        h.map((t) => `<tr><td>${escapeHtml(new Date(t.date).toLocaleDateString("fr-FR"))}</td><td>${escapeHtml(t.distance_km)}</td>` +
                     `<td>${escapeHtml(t.charge_kg)} kg</td><td>${escapeHtml(t.statut)}</td></tr>`).join("") + `</tbody></table>`
      : `<p class="pc-vide">Aucune tournée pour ce camion.</p>`;
    ouvrirModal("modal-histo");
  } catch (e) { showToast(e.message, "error"); }
}

// Les chauffeurs viennent de /api/trucks/chauffeurs, car /api/users est réservé à l'admin.
async function chargerChauffeurs() {
  try {
    const liste = await apiFetch("/api/trucks/chauffeurs");
    document.getElementById("c-chauffeur").innerHTML += liste
      .map((u) => `<option value="${escapeHtml(u.id)}">${escapeHtml(u.nom)}</option>`).join("");
  } catch (_) { /* champ optionnel */ }
}

document.addEventListener("DOMContentLoaded", async () => {
  const user = await initAuthLayout(["admin", "operateur"]);
  if (!user) return;
  document.getElementById("form-camion").onsubmit = enregistrer;
  document.getElementById("c-annuler").onclick = reinitialiser;
  document.querySelectorAll("[data-fermer]").forEach((b) => (b.onclick = () => fermerModal(b.dataset.fermer)));
  await chargerChauffeurs();
  charger();
});
