import streamlit as st
import psycopg2
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from datetime import date

# ============================================================
# CONFIGURACIÓN
# ============================================================
DB_CONFIG = {
    "host": st.secrets["DB_HOST"],
    "port": st.secrets["DB_PORT"],
    "dbname": st.secrets["DB_NAME"],
    "user": st.secrets["DB_USER"],
    "password": st.secrets["DB_PASS"]
}

st.set_page_config(page_title="ElGalloGames", page_icon="🐓", layout="wide")

# ============================================================
# CONEXIÓN
# ============================================================
@st.cache_resource
def get_connection():
    return psycopg2.connect(**DB_CONFIG)

def get_cur():
    conn = get_connection()
    if conn.closed:
        st.cache_resource.clear()
        conn = get_connection()
    return conn, conn.cursor()

def run_query(query, params=None):
    conn, cur = get_cur()
    cur.execute(query, params or ())
    cols = [d[0] for d in cur.description]
    rows = cur.fetchall()
    return pd.DataFrame(rows, columns=cols)

def run_insert(query, params):
    conn, cur = get_cur()
    cur.execute(query, params)
    result = cur.fetchone()
    conn.commit()
    return result

# ============================================================
# SIDEBAR
# ============================================================
st.sidebar.image("https://i.imgur.com/0y0y0y0.png", width=80)
st.sidebar.title("🐓 ElGalloGames")
pagina = st.sidebar.radio("Navegación", [
    "📦 Stock Disponible",
    "💰 Registrar Venta",
    "📊 Ventas e Ingresos",
    "🎮 Gestión de Cuentas"
])

# ============================================================
# PÁGINA 1: STOCK DISPONIBLE
# ============================================================
if pagina == "📦 Stock Disponible":
    st.title("📦 Stock Disponible")
    st.caption("Cuentas disponibles para vender hoy")

    df = run_query("""
        SELECT
            j.nombre AS juego,
            COUNT(DISTINCT cj.cuenta_id) AS total_cuentas,
            SUM(CASE
                WHEN c.fecha_ultima_transferencia IS NULL
                     OR CURRENT_DATE - c.fecha_ultima_transferencia > 90
                THEN 1 ELSE 0
            END) AS disponibles_transferencia,
            pr.precio_ultima_venta,
            pr.fecha_ultima_venta
        FROM juegos j
        JOIN cuenta_juegos cj ON cj.juego_id = j.id
        JOIN cuentas c ON c.id = cj.cuenta_id AND c.activa = TRUE
        LEFT JOIN precios_referencia pr ON pr.juego_id = j.id
        GROUP BY j.id, j.nombre, pr.precio_ultima_venta, pr.fecha_ultima_venta
        ORDER BY disponibles_transferencia DESC, j.nombre
    """)

    # Métricas resumen
    col1, col2, col3 = st.columns(3)
    col1.metric("Total juegos en catálogo", len(df))
    col2.metric("Juegos con stock disponible", len(df[df['disponibles_transferencia'] > 0]))
    col3.metric("Total cuentas activas", int(df['total_cuentas'].sum()))

    st.divider()

    # Filtro
    busqueda = st.text_input("🔍 Buscar juego", placeholder="Ej: GTA, FIFA, Minecraft...")
    solo_disponibles = st.checkbox("Mostrar solo juegos con stock disponible", value=True)

    if busqueda:
        df = df[df['juego'].str.contains(busqueda, case=False, na=False)]
    if solo_disponibles:
        df = df[df['disponibles_transferencia'] > 0]

    # Tabla
    df_display = df.rename(columns={
        'juego': 'Juego',
        'total_cuentas': 'Total Cuentas',
        'disponibles_transferencia': 'Disponibles (Transferencia)',
        'precio_ultima_venta': 'Último Precio ($)',
        'fecha_ultima_venta': 'Fecha Última Venta'
    })

    st.dataframe(
        df_display,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Último Precio ($)": st.column_config.NumberColumn(format="$%.0f"),
        }
    )

    # Ver credenciales de un juego
    st.divider()
    st.subheader("🔑 Ver credenciales disponibles")
    juegos_disponibles = df['juego'].tolist()

    if juegos_disponibles:
        juego_sel = st.selectbox("Seleccioná un juego", juegos_disponibles)
        if juego_sel:
            cuentas = run_query("""
                SELECT
                    c.id,
                    c.mail,
                    c.contrasena,
                    c.contrasena_app,
                    c.fecha_ultima_transferencia,
                    CASE
                        WHEN c.fecha_ultima_transferencia IS NULL
                             OR CURRENT_DATE - c.fecha_ultima_transferencia > 90
                        THEN '✅ Disponible'
                        ELSE '⏳ En espera'
                    END AS estado_transferencia,
                    CASE
                        WHEN c.fecha_ultima_transferencia IS NOT NULL
                        THEN c.fecha_ultima_transferencia + 90
                        ELSE NULL
                    END AS disponible_desde
                FROM cuentas c
                JOIN cuenta_juegos cj ON cj.cuenta_id = c.id
                JOIN juegos j ON j.id = cj.juego_id
                WHERE j.nombre = %s AND c.activa = TRUE
                ORDER BY c.fecha_ultima_transferencia ASC NULLS FIRST
            """, (juego_sel,))

            st.dataframe(cuentas, use_container_width=True, hide_index=True)
    else:
        st.info("No hay juegos con stock disponible.")

# ============================================================
# PÁGINA 2: REGISTRAR VENTA
# ============================================================
elif pagina == "💰 Registrar Venta":
    st.title("💰 Registrar Venta")

    # Cargar juegos con stock
    juegos_df = run_query("""
        SELECT DISTINCT j.id, j.nombre,
            SUM(CASE
                WHEN c.fecha_ultima_transferencia IS NULL
                     OR CURRENT_DATE - c.fecha_ultima_transferencia > 90
                THEN 1 ELSE 0
            END) AS disponibles,
            pr.precio_ultima_venta
        FROM juegos j
        JOIN cuenta_juegos cj ON cj.juego_id = j.id
        JOIN cuentas c ON c.id = cj.cuenta_id AND c.activa = TRUE
        LEFT JOIN precios_referencia pr ON pr.juego_id = j.id
        GROUP BY j.id, j.nombre, pr.precio_ultima_venta
        ORDER BY j.nombre
    """)

    col1, col2 = st.columns(2)

    with col1:
        juego_nombre = st.selectbox("🎮 Juego", juegos_df['nombre'].tolist())
        juego_row = juegos_df[juegos_df['nombre'] == juego_nombre].iloc[0]
        juego_id = int(juego_row['id'])
        ultimo_precio = juego_row['precio_ultima_venta']

        if ultimo_precio:
            st.info(f"💡 Último precio registrado: **${ultimo_precio:,.0f}**")

    with col2:
        modalidad = st.selectbox("📋 Modalidad", ["transferencia", "en_cuenta"])

    # Cargar cuentas disponibles para ese juego
    if modalidad == "transferencia":
        cuentas_df = run_query("""
            SELECT c.id, c.mail, c.contrasena, c.contrasena_app,
                   c.fecha_ultima_transferencia
            FROM cuentas c
            JOIN cuenta_juegos cj ON cj.cuenta_id = c.id
            WHERE cj.juego_id = %s AND c.activa = TRUE
            AND (c.fecha_ultima_transferencia IS NULL
                 OR CURRENT_DATE - c.fecha_ultima_transferencia > 90)
            ORDER BY c.fecha_ultima_transferencia ASC NULLS FIRST
        """, (juego_id,))
    else:
        cuentas_df = run_query("""
            SELECT c.id, c.mail, c.contrasena, c.contrasena_app,
                   c.fecha_ultima_venta_en_cuenta
            FROM cuentas c
            JOIN cuenta_juegos cj ON cj.cuenta_id = c.id
            WHERE cj.juego_id = %s AND c.activa = TRUE
            ORDER BY c.fecha_ultima_venta_en_cuenta ASC NULLS FIRST
        """, (juego_id,))

    if cuentas_df.empty:
        st.warning("⚠️ No hay cuentas disponibles para este juego en esta modalidad.")
    else:
        cuenta_opciones = {
            f"{row['mail']}": int(row['id'])
            for _, row in cuentas_df.iterrows()
        }

        cuenta_sel_mail = st.selectbox("📧 Cuenta a vender", list(cuenta_opciones.keys()))
        cuenta_id = cuenta_opciones[cuenta_sel_mail]
        cuenta_row = cuentas_df[cuentas_df['id'] == cuenta_id].iloc[0]

        st.code(f"Mail: {cuenta_row['mail']}\nContraseña: {cuenta_row['contrasena']}" +
                (f"\nContraseña App: {cuenta_row['contrasena_app']}" if cuenta_row['contrasena_app'] else ""))

        st.divider()

        col3, col4 = st.columns(2)
        with col3:
            precio = st.number_input("💵 Precio de venta ($)", min_value=0, value=int(ultimo_precio) if ultimo_precio else 0, step=500)
        with col4:
            comprador = st.text_input("👤 Usuario Instagram del comprador")

        fecha_venta = st.date_input("📅 Fecha de venta", value=date.today())
        notas = st.text_area("📝 Notas (opcional)")

        if st.button("✅ Registrar Venta", type="primary", use_container_width=True):
            if not comprador:
                st.error("Ingresá el usuario del comprador.")
            elif precio <= 0:
                st.error("Ingresá un precio válido.")
            else:
                # Insertar venta
                run_insert("""
                    INSERT INTO ventas (fecha, cuenta_id, juego_id, precio, comprador, modalidad, notas)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING id
                """, (fecha_venta, cuenta_id, juego_id, precio, comprador, modalidad, notas if notas else None))

                # Actualizar fecha en la cuenta
                conn, cur = get_cur()
                if modalidad == "transferencia":
                    cur.execute("UPDATE cuentas SET fecha_ultima_transferencia = %s WHERE id = %s",
                                (fecha_venta, cuenta_id))
                else:
                    cur.execute("UPDATE cuentas SET fecha_ultima_venta_en_cuenta = %s WHERE id = %s",
                                (fecha_venta, cuenta_id))
                conn.commit()

                st.success(f"✅ Venta registrada exitosamente — {juego_nombre} a ${precio:,} para @{comprador}")
                st.balloons()

# ============================================================
# PÁGINA 3: VENTAS E INGRESOS
# ============================================================
elif pagina == "📊 Ventas e Ingresos":
    st.title("📊 Ventas e Ingresos")

    # Métricas del mes actual
    mes_actual = run_query("""
        SELECT
            COUNT(*) AS ventas,
            COALESCE(SUM(precio), 0) AS ingresos
        FROM ventas
        WHERE DATE_TRUNC('month', fecha) = DATE_TRUNC('month', CURRENT_DATE)
    """)

    mes_anterior = run_query("""
        SELECT
            COUNT(*) AS ventas,
            COALESCE(SUM(precio), 0) AS ingresos
        FROM ventas
        WHERE DATE_TRUNC('month', fecha) = DATE_TRUNC('month', CURRENT_DATE - INTERVAL '1 month')
    """)

    col1, col2, col3 = st.columns(3)
    ventas_mes = int(mes_actual['ventas'].iloc[0])
    ingresos_mes = float(mes_actual['ingresos'].iloc[0])
    ventas_ant = int(mes_anterior['ventas'].iloc[0])
    ingresos_ant = float(mes_anterior['ingresos'].iloc[0])

    col1.metric("Ventas este mes", ventas_mes,
                delta=f"{ventas_mes - ventas_ant:+d} vs mes anterior")
    col2.metric("Ingresos este mes", f"${ingresos_mes:,.0f}",
                delta=f"${ingresos_mes - ingresos_ant:+,.0f} vs mes anterior")
    col3.metric("Precio promedio de venta", f"${ingresos_mes/ventas_mes:,.0f}" if ventas_mes > 0 else "$0")

    st.divider()

    # Ventas por mes
    st.subheader("Ventas por mes")

    col_filtro1, col_filtro2 = st.columns(2)
    with col_filtro1:
        metrica = st.radio("Ver por", ["Ingresos ($)", "Cantidad de ventas"], horizontal=True)
    with col_filtro2:
        meses_mostrar = st.slider("Últimos N meses", min_value=3, max_value=36, value=12)

    ventas_mes_df = run_query(f"""
        SELECT
            TO_CHAR(DATE_TRUNC('month', fecha), 'Mon YYYY') AS mes,
            DATE_TRUNC('month', fecha) AS fecha_orden,
            COUNT(*) AS cantidad,
            SUM(precio) AS ingresos
        FROM ventas
        GROUP BY DATE_TRUNC('month', fecha)
        ORDER BY fecha_orden DESC
        LIMIT {meses_mostrar}
    """)
    ventas_mes_df = ventas_mes_df.sort_values('fecha_orden')
    ventas_mes_df['mes'] = pd.to_datetime(ventas_mes_df['fecha_orden']).dt.strftime('%b %Y')

    y_col = 'ingresos' if metrica == "Ingresos ($)" else 'cantidad'
    y_label = "Ingresos ($)" if metrica == "Ingresos ($)" else "Cantidad de ventas"

    fig = px.bar(
        ventas_mes_df,
        x='mes',
        y=y_col,
        text=y_col,
        labels={'mes': 'Mes', y_col: y_label},
        color=y_col,
        color_continuous_scale='Blues',
    )
    fig.update_traces(
        texttemplate='$%{text:,.0f}' if metrica == "Ingresos ($)" else '%{text}',
        textposition='outside'
    )
    fig.update_layout(
        xaxis_title="",
        yaxis_title=y_label,
        coloraxis_showscale=False,
        plot_bgcolor='rgba(0,0,0,0)',
        height=400,
        margin=dict(t=20, b=20)
    )
    fig.update_xaxes(tickangle=-45)
    st.plotly_chart(fig, use_container_width=True)

    col_a, col_b = st.columns(2)

    with col_a:
        st.subheader("Top 10 juegos más vendidos")
        top_juegos = run_query("""
            SELECT j.nombre AS juego, COUNT(*) AS ventas
            FROM ventas v
            JOIN juegos j ON j.id = v.juego_id
            GROUP BY j.nombre
            ORDER BY ventas DESC
            LIMIT 10
        """)
        st.dataframe(top_juegos, use_container_width=True, hide_index=True)

    with col_b:
        st.subheader("Últimas 10 ventas")
        ultimas = run_query("""
            SELECT
                v.fecha,
                j.nombre AS juego,
                v.precio,
                v.comprador,
                v.modalidad
            FROM ventas v
            JOIN juegos j ON j.id = v.juego_id
            ORDER BY v.fecha DESC, v.id DESC
            LIMIT 10
        """)
        st.dataframe(ultimas, use_container_width=True, hide_index=True,
                     column_config={"precio": st.column_config.NumberColumn(format="$%.0f")})

# ============================================================
# PÁGINA 4: GESTIÓN DE CUENTAS
# ============================================================
elif pagina == "🎮 Gestión de Cuentas":
    st.title("🎮 Gestión de Cuentas")

    tab1, tab2 = st.tabs(["➕ Agregar cuenta nueva", "🔍 Ver / Editar cuentas"])

    with tab1:
        st.subheader("Agregar cuenta nueva")

        with st.form("nueva_cuenta"):
            mail = st.text_input("📧 Mail de la cuenta *")
            contrasena = st.text_input("🔒 Contraseña *")
            contrasena_app = st.text_input("🔑 Contraseña de App (opcional)")

            # Juegos de la cuenta
            st.markdown("**🎮 Juegos de esta cuenta**")
            juego1 = st.text_input("Juego 1 *")
            juego2 = st.text_input("Juego 2 (opcional)")

            fecha_transf = st.date_input("Fecha última transferencia (si aplica)", value=None)
            fecha_cuenta = st.date_input("Fecha última venta en cuenta (si aplica)", value=None)
            notas = st.text_area("Notas (opcional)")

            submitted = st.form_submit_button("✅ Agregar cuenta", type="primary")

            if submitted:
                if not mail or not contrasena or not juego1:
                    st.error("Mail, contraseña y al menos un juego son obligatorios.")
                else:
                    conn, cur = get_cur()
                    try:
                        cur.execute("""
                            INSERT INTO cuentas (mail, contrasena, contrasena_app,
                                fecha_ultima_transferencia, fecha_ultima_venta_en_cuenta, notas)
                            VALUES (%s, %s, %s, %s, %s, %s) RETURNING id
                        """, (mail.strip(), contrasena.strip(),
                              contrasena_app.strip() if contrasena_app else None,
                              fecha_transf, fecha_cuenta,
                              notas if notas else None))
                        cuenta_id = cur.fetchone()[0]

                        for nombre_juego in [juego1, juego2]:
                            if nombre_juego and nombre_juego.strip():
                                cur.execute("SELECT id FROM juegos WHERE nombre = %s", (nombre_juego.strip(),))
                                row = cur.fetchone()
                                if row:
                                    juego_id = row[0]
                                else:
                                    cur.execute("INSERT INTO juegos (nombre) VALUES (%s) RETURNING id", (nombre_juego.strip(),))
                                    juego_id = cur.fetchone()[0]
                                cur.execute("INSERT INTO cuenta_juegos (cuenta_id, juego_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                                            (cuenta_id, juego_id))
                        conn.commit()
                        st.success(f"✅ Cuenta {mail} agregada correctamente.")
                    except Exception as e:
                        conn.rollback()
                        st.error(f"Error: {e}")

    with tab2:
        st.subheader("Buscar cuenta")
        busqueda = st.text_input("🔍 Buscar por mail o juego")

        if busqueda:
            cuentas = run_query("""
                SELECT
                    c.id,
                    c.mail,
                    c.contrasena,
                    c.contrasena_app,
                    array_agg(j.nombre) AS juegos,
                    c.fecha_ultima_transferencia,
                    c.fecha_ultima_venta_en_cuenta,
                    c.activa
                FROM cuentas c
                LEFT JOIN cuenta_juegos cj ON cj.cuenta_id = c.id
                LEFT JOIN juegos j ON j.id = cj.juego_id
                WHERE c.mail ILIKE %s OR j.nombre ILIKE %s
                GROUP BY c.id, c.mail, c.contrasena, c.contrasena_app,
                         c.fecha_ultima_transferencia, c.fecha_ultima_venta_en_cuenta, c.activa
                LIMIT 20
            """, (f"%{busqueda}%", f"%{busqueda}%"))

            if cuentas.empty:
                st.info("No se encontraron cuentas.")
            else:
                st.dataframe(cuentas, use_container_width=True, hide_index=True)

                # Desactivar cuenta
                st.divider()
                cuenta_id_desactivar = st.number_input("ID de cuenta a desactivar", min_value=1, step=1)
                if st.button("🚫 Desactivar cuenta", type="secondary"):
                    conn, cur = get_cur()
                    cur.execute("UPDATE cuentas SET activa = FALSE WHERE id = %s", (cuenta_id_desactivar,))
                    conn.commit()
                    st.success(f"Cuenta {cuenta_id_desactivar} desactivada.")