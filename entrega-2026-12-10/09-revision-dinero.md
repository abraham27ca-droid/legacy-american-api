# PARA REVISIÓN DE ANDRÉS — 4. EL DINERO

**Estado: PARA APROBACIÓN. Los paquetes y enlaces existen en el
servidor desde antes de esta orden; NO se ha activado ningún cobro
nuevo. Nada cambia hasta que Andrés lo revise y apruebe parte por
parte (orden del 2026-12-10 21:29 PST).**

## Paquetes y precios

| Paquete | Precio | Créditos | Enlace de pago (Stripe) |
|---|---|---|---|
| Starter | **$5** | 100 | https://buy.stripe.com/00w8wObb5arv5kpccw1B600 |
| Professional | **$40** | 1,000 | https://buy.stripe.com/3cIaEW2Ez8jnfZ3ekE1B601 |
| Volume | **$300** | 10,000 | https://buy.stripe.com/00w8wOa71arv3ch4K41B602 |

Cada llamada a la API consume créditos (1 crédito por llamada de
consulta). La llave demo de prueba no cuesta: se renueva sola con su
asignación diaria y **no genera cobros a nadie**.

## Cómo y cuándo se cobra

1. El cliente entra al enlace de Stripe del paquete y paga con su
   tarjeta. **El cobro lo hace Stripe en el momento del pago**, por
   adelantado. La API nunca ve ni guarda el número de tarjeta.
2. Confirmado el pago, se emite la **llave vendida** del comprador con
   los créditos de su paquete. Toda llave vendida **responde a la
   llave maestra** de Andrés (ver su uso, límites, corte sin reembolso
   según la cláusula). **Hoy esta emisión es manual** (el servidor aún
   no tiene conexión automática pago→llave; esa automatización es
   parte de lo que el dueño debe aprobar).
3. El cliente usa su llave vendida; cada llamada descuenta créditos de
   su saldo. Sin saldo, el servidor responde 402 hasta que compre otro
   paquete. **No hay cargos sorpresa ni renovaciones automáticas.**

## A dónde cae el dinero

- Los pagos entran a la cuenta de Stripe **LEGACY AMERICAN**
  (acct_1Tl1sXAqxjWM3ZSE).
- De ahí, los depósitos (payouts) salen a la cuenta **Wise terminada
  en 8249** que el dueño ya tiene conectada.
- Stripe descuenta su comisión estándar por cada pago antes del
  depósito (la tarifa exacta vigente la confirma Stripe en su panel).

## Estado real hoy (verificado)

- Ventas verificadas hasta hoy: **$0** (sin cargos en la cuenta).
- Los enlaces están activos en la página de compra de la API
  (`/v1/buy`), que es el canal para las IAs/clientes de la API.
- La web pública (cuando el dueño la apruebe) mostrará los mismos tres
  enlaces; **la web está sin publicar y sin indexar** por orden del
  dueño.

## Cursos — dinero del modelo conector

La categoría de cursos **no vende nada**: el estudiante paga su curso
**al proveedor**, fuera de la plataforma. El único ingreso posible de
esta categoría para LEGACY AMERICAN es la **comisión o pago por
referido que el proveedor pague por la conexión** (programas de
afiliación/referidos de los propios proveedores, dados de alta por el
dueño con sus cuentas). Hoy **no hay ningún programa de referido dado
de alta ni un centavo cobrado por cursos**: es un modelo diseñado y
documentado, pendiente de que el dueño apruebe y dé de alta los
programas. La información de cursos es y seguirá siendo gratuita
para el público.

## Pendiente de tu aprobación

1. ¿Los precios quedan $5 / $40 / $300 con 100 / 1,000 / 10,000
   créditos? Sí / No / Otros montos.
2. ¿Se construye la automatización pago→llave (que la llave vendida
   llegue sola al pagar), o se sigue emitiendo a mano?
3. ¿La cuenta de depósito sigue siendo la Wise terminada en 8249?
