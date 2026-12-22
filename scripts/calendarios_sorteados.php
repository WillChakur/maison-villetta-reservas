<?php
// Entra no lugar do calendarios.php do site quando scripts/comparar_com_php.py roda.
// A função existe porque o disponibilidade.php carrega este arquivo com require
// e uma variável solta aqui trocaria a de mesmo nome lá.
return (static function (): array {
    $base = 'http://testes:9000/' . (int) $_GET['rodada'];
    $links = [];
    foreach (['maison', 'villetta', 'piemont'] as $chale) {
        $links[$chale] = ["$base/$chale/airbnb.ics", "$base/$chale/google.ics"];
    }
    return $links;
})();
