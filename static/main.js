const errorBox = document.getElementById("command-error");
const buttons = document.querySelectorAll("button");

// Sends a command to the heat pump, then reloads the page to show its new state
const sendCommand = async (url) => {
    errorBox.hidden = true;
    buttons.forEach((button) => button.disabled = true);
    try {
        const response = await fetch(url);
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }
        location.reload();
    } catch (error) {
        console.log(error);
        errorBox.textContent = "La commande n'a pas pu être confirmée. Rechargez la page pour vérifier l'état.";
        errorBox.hidden = false;
        buttons.forEach((button) => button.disabled = false);
    }
};

document.querySelectorAll("[data-command]").forEach((button) => {
    button.onclick = () => sendCommand(button.dataset.command);
});

// Settings: − and + change the value, "Appliquer" sends it
document.querySelectorAll("[data-setting]").forEach((form) => {
    const input = form.querySelector("input");
    form.querySelectorAll("[data-step]").forEach((button) => {
        button.onclick = () => button.dataset.step > 0 ? input.stepUp() : input.stepDown();
    });
    form.onsubmit = (event) => {
        event.preventDefault();
        sendCommand(form.dataset.setting + input.value);
    };
});
