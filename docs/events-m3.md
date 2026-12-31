# M3.2 — eventos, IRQ y espera sin tráfico de bus

Nexo8 ISA v0.2, extensión experimental binariamente compatible con v0.1 (los 27 opcodes previos conservan su semántica y codificación). El objetivo es eliminar actividad de polling sin añadir ciclos al camino normal de ejecución, y medir el coste hardware. No se afirma reducción de vatios medida; el reloj físico y periféricos siguen funcionando.

## ISA y precisión

| Opcode | Instrucción | Semántica |
|---|---|---|
| 02 | WFE | Retira una vez y entra en espera, sin transacciones ni retiros adicionales. Despierta al observar cualquier evento enmascarado (incluso IE=0); si IE=1 y no hay handler activo, entra al IRQ. Un evento ya pendiente evita quedar bloqueado. |
| 03 | EI | Habilita IRQ; si hay evento enmascarado al retirar EI, se toma antes de siguiente fetch. Dentro de handler no permite anidamiento. |
| 04 | DI | Deshabilita IRQ; no deshabilita el despertar por WFE. DI gana sobre petición simultánea. |
| 05 | IRET | Solo válido en handler; restaura PC/A/X/Z/C, IE=1 y sale de handler. Fuera de IRQ: fallo de opcode. Se permite retirar una instrucción normal antes de reentrada. |

Reset: IE=0, contexto inactivo. HLT sigue siendo terminal (solo reset). IRQ se muestrea al retirar una instrucción, **no** se cancela una transferencia pendiente: una IRQ llegada durante un acceso lento espera su terminación y la siguiente frontera válida. En la máquina multiciclo existente esa decisión se añade al final del retiro, sin un estado de arbitraje adicional en cada instrucción. La entrada IRQ toma un ciclo sin bus después del retiro o despertar; guarda el PC de continuación, A, X, Z y C en 34 bits de registros sombra, activa el handler y salta a 000Fh. No hay tráfico de pila por entrada/IRET. El ISR puede usar CALL/PUSH normalmente, pero debe restaurar SP; no está protegido ni existe anidamiento. La línea de eventos del SoC es síncrona. No conectar pulsos asíncronos directamente.

La causa puede desaparecer después del muestreo (por ejemplo, una lectura RX que retira la última entrada); un handler debe tolerar FF07=0. Si la petición sigue activa al IRET, después de la siguiente instrucción normal se podrá volver a entrar. No hay vector automático distinto por causa; leer FF07 y servir/acknowledge según bits. WFE no para el reloj global: congela el estado del núcleo y anula bus, manteniendo UART y timer activos. No se implementa clock gating, PLL ni dominio de energía.

## MMIO

| Dirección | Acceso | Significado |
|---|---|---|
| FF06 | R/W | Máscara de eventos (reset 0): b0 UART RX/error, b1 timer |
| FF07 | R/W | Lectura indica causas sin máscara. W1C en b1 reconoce timer; b0 y bits altos escritos sin efecto |

RX es nivel: disponible, framing u overrun. Servir leyendo FF02 o limpiando errores por FF03; escritura FF07 no descarta RX. Timer es pendiente sticky cada 1 ms desde fin de inicialización, coalesce múltiples ticks y una coincidencia de tick/ack conserva el tick. El contador de tiempo FF04/05 sigue funcionando y tiene captura coherente. No contar ticks a partir de IRQ si se enmascaran durante más de 1 ms; usar uptime y diferencias modulares. Un evento enmascarado es `|(status & mask)`.

## NexoOS 0.2

Preserva los vectores 0003/06/09/0C, añade JMP en 000F. Monitor DI, máscara RX; `getc` consulta los bits, WFE si vacío y revalida después de despertar. Como RX es nivel, no pierde un byte recibido entre la consulta y espera. Cada retorno al prompt reconfigura DI y máscara RX. El vector por defecto deshabilita fuentes y restaura contexto: los programas de aplicación de 255 B deben mantenerse con IE=0; para experimentar con ISR se suministra firmware completo `firmware/irq_timer.asm`, que atiende cuatro ticks con un único ISR y bucle de primer plano. No hay todavía scheduler general, almacenamiento ni interrupciones anidadas. Las ABI de servicios existentes siguen experimentales.

## Benchmark reproducible

`make test-os` compara el monitor con la misma imagen salvo WFE reemplazada por NOP (exactamente un byte). Mismos parámetros RTL, UART y RAM; una ventana estable de 12.000 ciclos a 12 MHz después del prompt, sin datos RX. Se cuentan instrucciones retiradas, transacciones aceptadas, ciclos de espera y después latencia desde disponibilidad FIFO hasta lectura FF02 del primer carácter. Se verifica transcript completo (salvo reloj) en ambas variantes y backends RAM. La diferencia de actividad de bus es un proxy de actividad digital, no energía ni temperatura. No atribuir el ahorro a pausas de reloj físico.

Pruebas dirigidas: WFE con IE=0, evento pendiente, reset en espera, IRQ durante CALL backpressured, preservación de registros y no anidamiento, IRET fuera de IRQ, HLT terminal. Firmware IRQ timer sobre ambas RAM comprueba cuatro interrupciones y cero transacciones de pila. Las pruebas diferenciales anteriores cubren los 27 opcodes y EI/DI con la línea inactiva. WFE/IRET se cubren por separado con eventos y aserciones.

[Resultados cuantitativos y pruebas](m32-validation.md).
