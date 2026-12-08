package com.elevora.jarvis;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONObject;

import java.net.URLEncoder;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.Iterator;
import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

import okhttp3.MediaType;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;

/**
 * A mesma nuvem (Supabase) que o JARVIS do PC e o app usam.
 * Lê memória/agenda para o contexto e grava pedidos na fila que o PC aplica.
 */
public final class Nuvem {

    public static final String PREFS = "jarvis";
    private static final MediaType JSON = MediaType.get("application/json; charset=utf-8");

    public static final OkHttpClient HTTP = new OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(0, TimeUnit.SECONDS)          // WebSocket do Gemini fica aberto
            .pingInterval(20, TimeUnit.SECONDS)
            .build();

    private final JSONObject cfg;
    private final String sessao;

    private Nuvem(JSONObject cfg) {
        this.cfg = cfg;
        this.sessao = "celular-" + LocalDate.now().format(DateTimeFormatter.BASIC_ISO_DATE);
    }

    /** Configuração copiada do app (mesmas chaves do QR code do PC). */
    public static Nuvem carregar(Context ctx) {
        SharedPreferences p = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        String bruto = p.getString("cfg", "");
        if (bruto == null || bruto.isEmpty()) return null;
        try {
            JSONObject c = new JSONObject(bruto);
            if (c.optString("u").isEmpty() || c.optString("g").isEmpty()) return null;
            return new Nuvem(c);
        } catch (Exception e) {
            return null;
        }
    }

    public String chaveGemini() { return cfg.optString("g"); }
    public String nome() { return cfg.optString("n", "JARVIS"); }

    // ── REST ────────────────────────────────────────────────────────────────

    private Request.Builder req(String caminho) {
        String k = cfg.optString("k");
        Request.Builder b = new Request.Builder()
                .url(cfg.optString("u") + "/rest/v1/" + caminho)
                .header("apikey", k)
                .header("x-jarvis-token", cfg.optString("t"))
                .header("Content-Type", "application/json");
        if (!k.startsWith("sb_")) b.header("Authorization", "Bearer " + k);
        return b;
    }

    private String get(String caminho) throws Exception {
        try (Response r = HTTP.newCall(req(caminho).get().build()).execute()) {
            String corpo = r.body() != null ? r.body().string() : "";
            if (!r.isSuccessful()) throw new Exception("nuvem HTTP " + r.code());
            return corpo;
        }
    }

    private void post(String tabela, JSONArray linhas) throws Exception {
        Request q = req(tabela).header("Prefer", "return=minimal")
                .post(RequestBody.create(linhas.toString(), JSON)).build();
        try (Response r = HTTP.newCall(q).execute()) {
            if (!r.isSuccessful()) throw new Exception("nuvem HTTP " + r.code());
        }
    }

    public void gravarTurno(String quem, String texto) {
        if (texto == null || texto.trim().isEmpty()) return;
        try {
            JSONObject t = new JSONObject();
            t.put("uid", sessao + "-" + System.currentTimeMillis() + "-" + UUID.randomUUID().toString().substring(0, 6));
            t.put("ts", LocalDateTime.now().withNano(0).toString());
            t.put("quem", quem);
            String x = texto.trim();
            t.put("texto", x.length() > 4000 ? x.substring(0, 4000) : x);
            t.put("sessao", sessao);
            post("jarvis_turnos", new JSONArray().put(t));
        } catch (Exception ignored) { }
    }

    private void pedir(JSONObject op) throws Exception {
        post("jarvis_fila", new JSONArray().put(new JSONObject().put("op", op)));
    }

    // ── Contexto (o mesmo que o app e o PC usam) ────────────────────────────

    private static final String[][] CATS = {
            {"identity", "Identidade"}, {"preferences", "Preferências"}, {"projects", "Projetos"},
            {"relationships", "Pessoas"}, {"wishes", "Desejos"}, {"notes", "Anotações"}};

    private static String rotulo(String cat) {
        for (String[] c : CATS) if (c[0].equals(cat)) return c[1];
        return cat;
    }

    private static String valor(Object v) {
        if (v instanceof JSONObject) return ((JSONObject) v).optString("value");
        return v == null ? "" : String.valueOf(v);
    }

    public String sistema() {
        JSONObject fatos = new JSONObject();
        JSONObject org = new JSONObject();
        JSONArray pend = new JSONArray();
        JSONArray rec = new JSONArray();
        try {
            JSONArray kv = new JSONArray(get("jarvis_kv?select=chave,valor&chave=in.(fatos,organizer)"));
            for (int i = 0; i < kv.length(); i++) {
                JSONObject row = kv.getJSONObject(i);
                try {
                    if ("fatos".equals(row.optString("chave"))) fatos = new JSONObject(row.optString("valor", "{}"));
                    if ("organizer".equals(row.optString("chave"))) org = new JSONObject(row.optString("valor", "{}"));
                } catch (Exception ignored) { }
            }
            pend = new JSONArray(get("jarvis_fila?select=op&aplicado=eq.false&order=criado.asc&limit=50"));
            rec = new JSONArray(get("jarvis_turnos?select=ts,quem,texto,sessao&quem=in.(usuario,jarvis)&order=ts.desc&limit=16"));
        } catch (Exception ignored) { }

        StringBuilder sb = new StringBuilder();
        String nome = nome();
        String usuario = cfg.optString("un");
        String agora = LocalDateTime.now().format(
                DateTimeFormatter.ofPattern("EEEE, d 'de' MMMM 'de' yyyy, HH:mm", new Locale("pt", "BR")));
        sb.append("Você é ").append(nome).append(", o assistente pessoal")
          .append(usuario.isEmpty() ? "" : " de " + usuario)
          .append(". Agora você está rodando no CELULAR dele, pela barrinha flutuante, mas é exatamente o mesmo ")
          .append(nome).append(" do PC: mesma memória, mesma agenda, mesmas conversas. Nunca diga que é outra versão.\n")
          .append("Responda em português do Brasil, em VOZ, curto e natural (1 a 3 frases).\n")
          .append("Agora é: ").append(agora).append(" (data ISO ").append(LocalDate.now()).append(").\n\n")
          .append("Ferramentas: salvar_memoria quando pedirem para lembrar algo; agenda para marcar/mudar/remover ")
          .append("eventos, tarefas, itens de lista e notas (datas AAAA-MM-DD a partir de hoje, horas HH:MM); ")
          .append("buscar_conversas antes de dizer que não lembra. O que você salva chega ao PC sozinho. ")
          .append("Você não controla o computador daqui.\n\n[MEMÓRIA]\n");

        Iterator<String> cats = fatos.keys();
        int n = 0;
        while (cats.hasNext()) {
            String cat = cats.next();
            JSONObject itens = fatos.optJSONObject(cat);
            if (itens == null || itens.length() == 0) continue;
            sb.append(rotulo(cat)).append(":\n");
            Iterator<String> ks = itens.keys();
            int c = 0;
            while (ks.hasNext() && c++ < 40) {
                String k = ks.next();
                String v = valor(itens.opt(k));
                sb.append("- ").append(k).append(": ").append(v.length() > 200 ? v.substring(0, 200) : v).append('\n');
                n++;
            }
        }
        if (n == 0) sb.append("(vazia)\n");

        sb.append("\n[AGENDA]\nEventos:\n");
        String hoje = LocalDate.now().toString();
        JSONArray ev = org.optJSONArray("events");
        int ne = 0;
        if (ev != null) for (int i = 0; i < ev.length() && ne < 40; i++) {
            JSONObject e = ev.optJSONObject(i);
            if (e == null || e.optString("date").compareTo(hoje) < 0) continue;
            sb.append("- ").append(e.optString("date")).append(' ').append(e.optString("time"))
              .append(' ').append(e.optString("title")).append('\n');
            ne++;
        }
        if (ne == 0) sb.append("nenhum\n");
        sb.append("Tarefas abertas:\n");
        JSONArray tk = org.optJSONArray("tasks");
        int nt = 0;
        if (tk != null) for (int i = 0; i < tk.length() && nt < 40; i++) {
            JSONObject t = tk.optJSONObject(i);
            if (t == null || t.optBoolean("done")) continue;
            sb.append("- ").append(t.optString("title"));
            if (!t.optString("date").isEmpty()) sb.append(" até ").append(t.optString("date"));
            sb.append('\n');
            nt++;
        }
        if (nt == 0) sb.append("nenhuma\n");
        JSONObject listas = org.optJSONObject("lists");
        if (listas != null && listas.length() > 0) {
            sb.append("Listas:\n");
            Iterator<String> ln = listas.keys();
            while (ln.hasNext()) {
                String nomeLista = ln.next();
                JSONArray itens = listas.optJSONArray(nomeLista);
                sb.append("- ").append(nomeLista).append(": ");
                if (itens != null) for (int i = 0; i < itens.length(); i++) {
                    JSONObject it = itens.optJSONObject(i);
                    if (it == null) continue;
                    if (i > 0) sb.append(", ");
                    if (it.optBoolean("done")) sb.append('✓');
                    sb.append(it.optString("text", it.optString("title")));
                }
                sb.append('\n');
            }
        }

        sb.append("\n[PEDIDOS FEITOS PELO CELULAR AINDA NÃO APLICADOS NO PC — já valem]\n");
        if (pend.length() == 0) sb.append("nenhum\n");
        for (int i = 0; i < pend.length(); i++) {
            JSONObject op = pend.optJSONObject(i) != null ? pend.optJSONObject(i).optJSONObject("op") : null;
            if (op != null) sb.append("- ").append(op.toString()).append('\n');
        }

        sb.append("\n[ÚLTIMAS FALAS (PC e celular) — só contexto]\n");
        for (int i = rec.length() - 1; i >= 0; i--) {
            JSONObject t = rec.optJSONObject(i);
            if (t == null) continue;
            String x = t.optString("texto");
            sb.append(t.optString("quem").equals("usuario") ? "Usuário" : "Você")
              .append(t.optString("sessao").startsWith("celular") ? " (celular): " : " (PC): ")
              .append(x.length() > 160 ? x.substring(0, 160) : x).append('\n');
        }
        return sb.toString();
    }

    // ── Ferramentas ─────────────────────────────────────────────────────────

    private static JSONObject prop(String tipo, String desc) throws Exception {
        JSONObject o = new JSONObject().put("type", tipo);
        if (desc != null) o.put("description", desc);
        return o;
    }

    public static JSONArray ferramentas() {
        try {
            JSONArray decl = new JSONArray();
            decl.put(new JSONObject().put("name", "salvar_memoria")
                    .put("description", "Guarda um fato na memória permanente (a mesma do PC).")
                    .put("parameters", new JSONObject().put("type", "OBJECT")
                            .put("properties", new JSONObject()
                                    .put("categoria", prop("STRING", "identity | preferences | projects | relationships | wishes | notes"))
                                    .put("chave", prop("STRING", "nome curto do fato, ex.: aniversario_mae"))
                                    .put("valor", prop("STRING", "o que lembrar")))
                            .put("required", new JSONArray().put("chave").put("valor"))));
            decl.put(new JSONObject().put("name", "esquecer_memoria")
                    .put("description", "Apaga um fato da memória.")
                    .put("parameters", new JSONObject().put("type", "OBJECT")
                            .put("properties", new JSONObject()
                                    .put("categoria", prop("STRING", null))
                                    .put("chave", prop("STRING", null)))
                            .put("required", new JSONArray().put("chave"))));
            decl.put(new JSONObject().put("name", "agenda")
                    .put("description", "Muda a agenda/organizador (o mesmo do PC). Para LER use o bloco [AGENDA].")
                    .put("parameters", new JSONObject().put("type", "OBJECT")
                            .put("properties", new JSONObject()
                                    .put("action", prop("STRING", "add_event, move_event, remove_event, add_task, complete_task, reopen_task, remove_task, add_item, check_item, remove_item, clear_list, add_note, remove_note"))
                                    .put("title", prop("STRING", "título do evento/tarefa/nota, ou o item da lista"))
                                    .put("date", prop("STRING", "AAAA-MM-DD"))
                                    .put("time", prop("STRING", "HH:MM"))
                                    .put("list", prop("STRING", "nome da lista (padrão compras)"))
                                    .put("priority", prop("STRING", "baixa | media | alta"))
                                    .put("remind_minutes", prop("INTEGER", "evento: avisar quantos minutos antes"))
                                    .put("note", prop("STRING", null))
                                    .put("new_title", prop("STRING", "move_event: novo título")))
                            .put("required", new JSONArray().put("action"))));
            decl.put(new JSONObject().put("name", "buscar_conversas")
                    .put("description", "Procura em todas as conversas antigas (PC e celular).")
                    .put("parameters", new JSONObject().put("type", "OBJECT")
                            .put("properties", new JSONObject().put("consulta", prop("STRING", null)))
                            .put("required", new JSONArray().put("consulta"))));
            return new JSONArray().put(new JSONObject().put("functionDeclarations", decl));
        } catch (Exception e) {
            return new JSONArray();
        }
    }

    public JSONObject executar(String nome, JSONObject a) {
        try {
            if (a == null) a = new JSONObject();
            switch (nome) {
                case "salvar_memoria": {
                    String cat = a.optString("categoria", "notes");
                    boolean ok = false;
                    for (String[] c : CATS) if (c[0].equals(cat)) ok = true;
                    pedir(new JSONObject().put("tipo", "lembrar").put("categoria", ok ? cat : "notes")
                            .put("chave", a.optString("chave")).put("valor", a.optString("valor")));
                    return new JSONObject().put("ok", true);
                }
                case "esquecer_memoria":
                    pedir(new JSONObject().put("tipo", "esquecer")
                            .put("categoria", a.optString("categoria", "notes")).put("chave", a.optString("chave")));
                    return new JSONObject().put("ok", true);
                case "agenda": {
                    JSONObject params = new JSONObject();
                    Iterator<String> ks = a.keys();
                    while (ks.hasNext()) {
                        String k = ks.next();
                        Object v = a.opt(k);
                        if (v != null && !"".equals(String.valueOf(v))) params.put(k, v);
                    }
                    pedir(new JSONObject().put("tipo", "organizer").put("params", params));
                    return new JSONObject().put("ok", true).put("obs", "registrado; o PC aplica na agenda dele");
                }
                case "buscar_conversas": {
                    String[] ws = a.optString("consulta").toLowerCase(Locale.ROOT).split("[^\\p{L}\\p{N}]+");
                    StringBuilder filtro = new StringBuilder();
                    int n = 0;
                    for (String w : ws) {
                        if (w.length() < 3 || n >= 4) continue;
                        if (n++ > 0) filtro.append(',');
                        filtro.append("texto.ilike.*").append(URLEncoder.encode(w, "UTF-8")).append('*');
                    }
                    JSONArray res = new JSONArray();
                    if (n > 0) {
                        JSONArray rows = new JSONArray(get("jarvis_turnos?select=ts,quem,texto&or=(" + filtro
                                + ")&order=ts.desc&limit=12"));
                        for (int i = 0; i < rows.length(); i++) {
                            JSONObject r = rows.getJSONObject(i);
                            String x = r.optString("texto");
                            res.put("[" + r.optString("ts") + "] " + r.optString("quem") + ": "
                                    + (x.length() > 300 ? x.substring(0, 300) : x));
                        }
                    }
                    return new JSONObject().put("resultados", res);
                }
                default:
                    return new JSONObject().put("erro", "ferramenta desconhecida");
            }
        } catch (Exception e) {
            try { return new JSONObject().put("erro", String.valueOf(e.getMessage())); }
            catch (Exception x) { return new JSONObject(); }
        }
    }
}
