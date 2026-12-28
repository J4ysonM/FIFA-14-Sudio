-- FIFA 14 Studio — Schema SQLite do Projeto Isolado
-- Versão do Schema: 1
-- Sempre ativar PRAGMA foreign_keys = ON ao abrir a conexão.

PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

-- 1. Metadados do projeto (isolamento e rastreabilidade do jogo original)
CREATE TABLE IF NOT EXISTS project_meta (
    id                  INTEGER PRIMARY KEY CHECK (id = 1),
    project_name        TEXT    NOT NULL,
    fifa_install_path   TEXT    NOT NULL,
    source_db_path      TEXT    NOT NULL,
    source_meta_xml     TEXT    NOT NULL,
    source_db_sha256    TEXT    NOT NULL,
    schema_version      INTEGER NOT NULL DEFAULT 1,
    next_custom_playerid INTEGER NOT NULL DEFAULT 250000,
    next_custom_nameid  INTEGER NOT NULL DEFAULT 50000,
    last_backup_path    TEXT,
    last_patch_at       TEXT,
    created_at          TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at          TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- 2. Nações (espelha tabela `nations` do FIFA 14)
CREATE TABLE IF NOT EXISTS nations (
    nationid        INTEGER PRIMARY KEY,
    nationname      TEXT    NOT NULL,
    isocountrycode  TEXT,
    confederationid INTEGER,
    top_tier        INTEGER NOT NULL DEFAULT 0,
    raw_json        TEXT    NOT NULL DEFAULT '{}'
);

-- 3. Times / Seleções (espelha tabela `teams` do FIFA 14)
CREATE TABLE IF NOT EXISTS teams (
    teamid                INTEGER PRIMARY KEY,
    teamname              TEXT    NOT NULL,
    teamnameabbr          TEXT,
    leagueid              INTEGER,
    nationid              INTEGER,
    assetid               INTEGER,
    homestadium           INTEGER,
    transferbudget        INTEGER NOT NULL DEFAULT 0,
    domesticprestige      INTEGER NOT NULL DEFAULT 1 CHECK (domesticprestige BETWEEN 1 AND 20),
    internationalprestige INTEGER NOT NULL DEFAULT 1 CHECK (internationalprestige BETWEEN 1 AND 20),
    raw_json              TEXT    NOT NULL DEFAULT '{}',
    FOREIGN KEY (nationid) REFERENCES nations(nationid) ON DELETE SET NULL
);

-- 4. Dicionário de nomes (FIFA 14 referencia IDs em vez de strings na tabela players)
CREATE TABLE IF NOT EXISTS playernames (
    nameid       INTEGER PRIMARY KEY,
    name         TEXT    NOT NULL,
    commentaryid INTEGER NOT NULL DEFAULT 900000,
    source_table TEXT    NOT NULL DEFAULT 'editedplayernames'
                         CHECK (source_table IN ('playernames', 'dcplayernames', 'editedplayernames'))
);

CREATE INDEX IF NOT EXISTS idx_playernames_name ON playernames(name);

-- 5. Jogadores (colunas principais tipadas + raw_json para round-trip sem perda)
CREATE TABLE IF NOT EXISTS players (
    playerid                INTEGER PRIMARY KEY,
    -- Identidade e nomes (IDs compatíveis com t3db)
    firstnameid             INTEGER NOT NULL DEFAULT 0,
    lastnameid              INTEGER NOT NULL DEFAULT 0,
    commonnameid            INTEGER NOT NULL DEFAULT 0,
    playerjerseynameid      INTEGER NOT NULL DEFAULT 0,
    -- Biografia
    nationality             INTEGER NOT NULL,
    birthdate               INTEGER NOT NULL, -- dias desde 1582-10-14 (padrão EA)
    height                  INTEGER NOT NULL DEFAULT 180 CHECK (height BETWEEN 150 AND 215),
    weight                  INTEGER NOT NULL DEFAULT 75  CHECK (weight BETWEEN 45 AND 120),
    preferredfoot           INTEGER NOT NULL DEFAULT 1   CHECK (preferredfoot IN (1, 2)), -- 1=Dir, 2=Esq
    weakfootabilitytypecode INTEGER NOT NULL DEFAULT 3   CHECK (weakfootabilitytypecode BETWEEN 1 AND 5),
    skillmoves              INTEGER NOT NULL DEFAULT 2   CHECK (skillmoves BETWEEN 0 AND 4), -- 0..4 (1..5 estrelas)
    preferredposition1      INTEGER NOT NULL CHECK (preferredposition1 BETWEEN 0 AND 27),
    preferredposition2      INTEGER NOT NULL DEFAULT -1 CHECK (preferredposition2 BETWEEN -1 AND 27),
    preferredposition3      INTEGER NOT NULL DEFAULT -1 CHECK (preferredposition3 BETWEEN -1 AND 27),
    preferredposition4      INTEGER NOT NULL DEFAULT -1 CHECK (preferredposition4 BETWEEN -1 AND 27),
    -- Overall e reputação
    overallrating           INTEGER NOT NULL DEFAULT 60 CHECK (overallrating BETWEEN 1 AND 99),
    potential               INTEGER NOT NULL DEFAULT 70 CHECK (potential BETWEEN 1 AND 99),
    internationalrep        INTEGER NOT NULL DEFAULT 1  CHECK (internationalrep BETWEEN 1 AND 5),
    -- Atributos principais (0..99 ou 1..99 conforme motor FIFA 14)
    acceleration            INTEGER NOT NULL DEFAULT 60 CHECK (acceleration BETWEEN 1 AND 99),
    sprintspeed             INTEGER NOT NULL DEFAULT 60 CHECK (sprintspeed BETWEEN 1 AND 99),
    agility                 INTEGER NOT NULL DEFAULT 60 CHECK (agility BETWEEN 1 AND 99),
    balance                 INTEGER NOT NULL DEFAULT 60 CHECK (balance BETWEEN 1 AND 99),
    jumping                 INTEGER NOT NULL DEFAULT 60 CHECK (jumping BETWEEN 1 AND 99),
    stamina                 INTEGER NOT NULL DEFAULT 60 CHECK (stamina BETWEEN 1 AND 99),
    strength                INTEGER NOT NULL DEFAULT 60 CHECK (strength BETWEEN 1 AND 99),
    reactions               INTEGER NOT NULL DEFAULT 60 CHECK (reactions BETWEEN 1 AND 99),
    ballcontrol             INTEGER NOT NULL DEFAULT 60 CHECK (ballcontrol BETWEEN 1 AND 99),
    dribbling               INTEGER NOT NULL DEFAULT 60 CHECK (dribbling BETWEEN 1 AND 99),
    finishing               INTEGER NOT NULL DEFAULT 60 CHECK (finishing BETWEEN 1 AND 99),
    shotpower               INTEGER NOT NULL DEFAULT 60 CHECK (shotpower BETWEEN 1 AND 99),
    longshots               INTEGER NOT NULL DEFAULT 60 CHECK (longshots BETWEEN 1 AND 99),
    shortpassing            INTEGER NOT NULL DEFAULT 60 CHECK (shortpassing BETWEEN 1 AND 99),
    longpassing             INTEGER NOT NULL DEFAULT 60 CHECK (longpassing BETWEEN 1 AND 99),
    vision                  INTEGER NOT NULL DEFAULT 60 CHECK (vision BETWEEN 1 AND 99),
    crossing                INTEGER NOT NULL DEFAULT 60 CHECK (crossing BETWEEN 1 AND 99),
    curve                   INTEGER NOT NULL DEFAULT 60 CHECK (curve BETWEEN 1 AND 99),
    freekickaccuracy        INTEGER NOT NULL DEFAULT 60 CHECK (freekickaccuracy BETWEEN 1 AND 99),
    headingaccuracy         INTEGER NOT NULL DEFAULT 60 CHECK (headingaccuracy BETWEEN 1 AND 99),
    interceptions           INTEGER NOT NULL DEFAULT 60 CHECK (interceptions BETWEEN 1 AND 99),
    marking                 INTEGER NOT NULL DEFAULT 60 CHECK (marking BETWEEN 1 AND 99),
    standingtackle          INTEGER NOT NULL DEFAULT 60 CHECK (standingtackle BETWEEN 1 AND 99),
    slidingtackle           INTEGER NOT NULL DEFAULT 60 CHECK (slidingtackle BETWEEN 1 AND 99),
    gkdiving                INTEGER NOT NULL DEFAULT 10 CHECK (gkdiving BETWEEN 1 AND 99),
    gkhandling              INTEGER NOT NULL DEFAULT 10 CHECK (gkhandling BETWEEN 1 AND 99),
    gkkicking               INTEGER NOT NULL DEFAULT 10 CHECK (gkkicking BETWEEN 1 AND 99),
    gkpositioning           INTEGER NOT NULL DEFAULT 10 CHECK (gkpositioning BETWEEN 1 AND 99),
    gkreflexes              INTEGER NOT NULL DEFAULT 10 CHECK (gkreflexes BETWEEN 1 AND 99),
    -- Aparência, assets e contrato
    headassetid             INTEGER NOT NULL DEFAULT 0,
    headclasscode           INTEGER NOT NULL DEFAULT 0,
    hairtypecode            INTEGER NOT NULL DEFAULT 0,
    contractvaliduntil      INTEGER NOT NULL DEFAULT 2016,
    -- Controle interno do Studio (não exportado para o t3db)
    is_custom               INTEGER NOT NULL DEFAULT 0 CHECK (is_custom IN (0, 1)),
    is_modified             INTEGER NOT NULL DEFAULT 0 CHECK (is_modified IN (0, 1)),
    raw_json                TEXT    NOT NULL DEFAULT '{}',
    FOREIGN KEY (nationality)        REFERENCES nations(nationid),
    FOREIGN KEY (firstnameid)        REFERENCES playernames(nameid),
    FOREIGN KEY (lastnameid)         REFERENCES playernames(nameid),
    FOREIGN KEY (commonnameid)       REFERENCES playernames(nameid),
    FOREIGN KEY (playerjerseynameid) REFERENCES playernames(nameid)
);

CREATE INDEX IF NOT EXISTS idx_players_nationality ON players(nationality);
CREATE INDEX IF NOT EXISTS idx_players_position    ON players(preferredposition1);
CREATE INDEX IF NOT EXISTS idx_players_overall     ON players(overallrating DESC);
CREATE INDEX IF NOT EXISTS idx_players_headasset   ON players(headassetid) WHERE headassetid > 0;

-- 6. Vínculo Time <-> Jogador (exclusão em cascata evita referências órfãs)
CREATE TABLE IF NOT EXISTS teamplayerlinks (
    artificialkey INTEGER PRIMARY KEY AUTOINCREMENT,
    teamid        INTEGER NOT NULL,
    playerid      INTEGER NOT NULL,
    jerseynumber  INTEGER NOT NULL DEFAULT 1 CHECK (jerseynumber BETWEEN 1 AND 99),
    position      INTEGER NOT NULL DEFAULT 28, -- 28=Reserves, 29=Sub
    is_captain    INTEGER NOT NULL DEFAULT 0 CHECK (is_captain IN (0, 1)),
    raw_json      TEXT    NOT NULL DEFAULT '{}',
    UNIQUE (teamid, playerid),
    FOREIGN KEY (teamid)   REFERENCES teams(teamid)     ON DELETE CASCADE,
    FOREIGN KEY (playerid) REFERENCES players(playerid) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_tpl_team   ON teamplayerlinks(teamid);
CREATE INDEX IF NOT EXISTS idx_tpl_player ON teamplayerlinks(playerid);

-- 7. Pool de IDs livres (reutilização segura de IDs após exclusões)
CREATE TABLE IF NOT EXISTS id_pool (
    entity_type TEXT    NOT NULL CHECK (entity_type IN ('player', 'name')),
    entity_id   INTEGER NOT NULL,
    freed_at    TEXT    NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (entity_type, entity_id)
);

-- 8. Log de auditoria (clareza total para o usuário em cada operação)
CREATE TABLE IF NOT EXISTS audit_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    action      TEXT    NOT NULL, -- ex: 'PLAYER_EDIT', 'PLAYER_DELETE', 'CSV_IMPORT', 'BACKUP', 'PATCH_INSTALL'
    entity_type TEXT,
    entity_id   INTEGER,
    message     TEXT    NOT NULL,
    details_json TEXT   NOT NULL DEFAULT '{}',
    created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- View prática para a grade de edição no frontend (já com nomes resolvidos)
CREATE VIEW IF NOT EXISTS vw_players_grid AS
SELECT
    p.playerid,
    COALESCE(NULLIF(cn.name, ''), fn.name || ' ' || ln.name) AS display_name,
    fn.name AS firstname,
    ln.name AS lastname,
    cn.name AS commonname,
    n.nationname AS nationality_name,
    p.nationality,
    p.preferredposition1,
    p.overallrating,
    p.potential,
    p.birthdate,
    p.preferredfoot,
    p.height,
    p.weight,
    p.is_custom,
    p.is_modified,
    GROUP_CONCAT(t.teamname, ', ') AS teams
FROM players p
LEFT JOIN playernames cn ON cn.nameid = p.commonnameid
LEFT JOIN playernames fn ON fn.nameid = p.firstnameid
LEFT JOIN playernames ln ON ln.nameid = p.lastnameid
LEFT JOIN nations n      ON n.nationid = p.nationality
LEFT JOIN teamplayerlinks tpl ON tpl.playerid = p.playerid
LEFT JOIN teams t             ON t.teamid = tpl.teamid
GROUP BY p.playerid;
